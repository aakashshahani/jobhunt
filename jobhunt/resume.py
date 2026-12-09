"""Build a one-page resume from library bullet ids.

The master prompt's FROZEN LaTeX SKELETON is the template: its preamble, header,
education, skills, publication and leadership blocks are used exactly as
written. A ResumeSpec only says which bullets go under each role, which projects
appear (in order) and which bullets they carry. Rewordings are allowed but go
through guard.check_rewrite first, so no number can appear that the library
does not state.

build() writes the .tex, compiles it twice with pdflatex, and reports the page
count and an ATS-style check of the PDF's text layer.
"""
from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from . import guard
from .library import Bullet, Library, tex_to_text

SKELETON_START = r"\documentclass"
SKELETON_END = r"\end{document}"
EXPERIENCE_ORDER = ("cssai", "premium", "usf")
_PLACEHOLDER = {"cssai": "CSSAI", "premium": "PREMIUM", "usf": "USF"}
US_COURSEWORK = ("Data Structures \\& Algorithms, Operating Systems, Distributed Systems, "
                 "Database Design")
FONT_SIZES = ("11pt", "10.5pt", "10pt")


@dataclass
class ProjectPick:
    id: str                       # library section id, e.g. "scholarlens"
    bullets: list[str]            # bullet ids, in order


@dataclass
class ResumeSpec:
    region: str = "us"            # "us" | "hk"
    experience: dict[str, list[str]] = field(default_factory=dict)  # section id -> bullet ids
    projects: list[ProjectPick] = field(default_factory=list)
    rewrites: dict[str, str] = field(default_factory=dict)  # bullet id -> plain-text rewording
    # bullet id -> other library bullets a merged rewording also draws facts from
    merged_from: dict[str, list[str]] = field(default_factory=dict)
    # projects whose links are left off (e.g. a repo that is not public yet)
    unlinked: list[str] = field(default_factory=list)
    # the skills block as plain text: technologies named there may appear in a rewording
    skills_text: str = ""
    font_size: str = "11pt"


@dataclass
class BuildResult:
    ok: bool
    tex_path: str = ""
    pdf_path: str = ""
    pages: int = 0
    problems: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    text_layer: str = ""


def skills_text(skel: str) -> str:
    """The Technical Skills block of the skeleton, as plain text."""
    a, b = skel.find("Technical Skills"), skel.find("section{Experience}")
    return tex_to_text(skel[a:b]) if a >= 0 and b > a else ""


def skeleton(master_text: str) -> str:
    sec = master_text.find("FROZEN LaTeX SKELETON")
    a = master_text.find(SKELETON_START, sec)
    b = master_text.find(SKELETON_END, a)
    if sec < 0 or a < 0 or b < 0:
        raise ValueError("master prompt has no FROZEN LaTeX SKELETON with a \\documentclass ... \\end{document}")
    return master_text[a:b + len(SKELETON_END)].replace("\r\n", "\n")


# ---------------------------------------------------------------- text -> tex
_ESC = {"\\": r"\textbackslash{}", "&": r"\&", "%": r"\%", "$": r"\$", "#": r"\#",
        "_": r"\_", "{": r"\{", "}": r"\}", "~": r"$\sim$", "^": r"\^{}",
        " ": "~"}  # a non-breaking space ("10 ms") keeps a number and its unit on one line
# a number with its unit ("650M", "28x", "91%", "15,000+"), but not a version inside a
# name ("GPT-4.1", "ESM-2", "T4") and not a number glued to letters on its left
_BOLD_NUM = re.compile(r"(?<![\w.+])(?<![A-Za-z]-)([+-]?\d[\d,]*(?:\.\d+)?(?:\s?%|[xkKMB]\b|\+)?)(?![A-Za-z]{2})")


def plain_to_tex(text: str) -> str:
    """Escape a plain-text bullet for LaTeX and bold its numbers (the house style)."""
    # control and line-separator characters would reach the PDF as hidden text
    text = re.sub(r"[\x00-\x1f\x7f\u2028\u2029]+", " ", text)
    # escape everything except %, which the number pass below needs to see
    out = "".join(c if c == "%" else _ESC.get(c, c) for c in text.strip())
    out = out.replace("\u2014", "-").replace("\u2013", "--")

    def bold(m: re.Match) -> str:
        tok = m.group(1).replace(" %", "%")
        tok = tok.replace(",", "{,}").replace("%", r"\%")
        return r"\textbf{" + tok + "}"
    out = _BOLD_NUM.sub(bold, out)
    # any % not attached to a number ("top-1% of teams" -> "1%" is caught above, a lone
    # "%" here) still needs escaping: a bare % comments out the rest of the LaTeX line
    return re.sub(r"(?<!\\)%", r"\\%", out)


# ---------------------------------------------------------------- assembly
def _item_list(lines: list[str], indent: str) -> str:
    inner = "\n".join(f"{indent}  \\resumeItem{{{t}}}" for t in lines)
    return f"{indent}\\resumeItemListStart\n{inner}\n{indent}\\resumeItemListEnd"


def section_text(lib: Library, section: str) -> str:
    """Every usable bullet of one role or project, as plain text."""
    return " ".join(b.text for b in lib.bullets if b.section == section and not b.retired)


def _bullet_tex(lib: Library, bid: str, spec: ResumeSpec, problems: list[str],
                warnings: list[str] | None = None) -> str:
    try:
        b = lib.get(bid)
    except KeyError as e:
        problems.append(str(e))
        return ""
    if b.retired:
        problems.append(f"{bid} is retired and may not be used")
    if bid in spec.rewrites:
        extra = []
        for other in spec.merged_from.get(bid, []):
            try:
                o = lib.get(other)
            except KeyError as e:
                problems.append(f"{bid}: {e}")
                continue
            # facts may only merge within one role or project, or a project's numbers
            # could end up under a job
            if o.section != b.section:
                problems.append(f"{bid}: cannot merge {other} from another section ({o.section})")
                continue
            extra.append(o)
        verdict = guard.check_rewrite(spec.rewrites[bid], [b, *extra], spec.skills_text,
                                      section_text(lib, b.section))
        problems.extend(f"{bid}: {p}" for p in verdict.problems)
        if warnings is not None:
            warnings.extend(f"{bid}: {w}" for w in verdict.warnings)
        return plain_to_tex(spec.rewrites[bid])
    # rules about one role only apply to its bullets; the page check below runs the global ones
    page_rules = guard.check_phrases(b.text, page=True)
    problems.extend(f"{bid}: {p}" for p in guard.check_phrases(b.text, b.section) if p not in page_rules)
    return b.tex


def assemble(lib: Library, master_text: str, spec: ResumeSpec,
             warnings: list[str] | None = None) -> tuple[str, list[str]]:
    """The finished LaTeX and the problems that block it. Rewording warnings (tools taken
    from the skills block) go into `warnings` when a list is given."""
    problems: list[str] = []
    tex = skeleton(master_text)
    if not spec.skills_text:
        spec.skills_text = skills_text(tex)

    if spec.font_size not in FONT_SIZES:
        problems.append(f"font_size must be one of {FONT_SIZES}")
    elif spec.font_size != "11pt":
        size = spec.font_size[:-2]
        # fix-cm lets Computer Modern scale to any size (otherwise 10.5pt quietly falls back)
        tex = tex.replace("\\documentclass[letterpaper,11pt]{article}",
                          "\\RequirePackage{fix-cm}\n\\documentclass[letterpaper,11pt]{article}\n"
                          f"\\usepackage{{scrextend}}\n\\changefontsizes{{{size}pt}}", 1)

    # header + region-specific lines
    if spec.region == "us":
        tex = re.sub(r"\+1 ([\d-]+) \(WhatsApp\)", r"\1", tex)
        tex = re.sub(r"\s*\$\|\$\s*\\mbox\{\\textbf\{Right to work in HK\}\}", "", tex)
        tex = re.sub(r" \\\\\n\s*\\textbf\{Spoken Languages\}\{[^\n]*\}", "", tex)
        course = (" \\begin{itemize}[leftmargin=0.15in, label={}]\n"
                  f"    \\small{{\\item{{\\textbf{{Relevant Coursework}}{{: {US_COURSEWORK}}}}}}}\n"
                  " \\end{itemize}\n \\vspace{-6pt}\n")
        tex = re.sub(r"(\\section\{Education\}.*?\\resumeSubHeadingListEnd\n)",
                     lambda m: m.group(1) + course, tex, count=1, flags=re.S)
    elif spec.region != "hk":
        problems.append("region must be 'us' or 'hk'")
    # drop the skeleton's commented coursework hint
    tex = re.sub(r"(?m)^% NOTE: \"Relevant coursework\".*\n(?:%.*\n)*", "", tex)

    # experience: replace each role's placeholder list with the chosen bullets. A role
    # left out of spec.experience is removed from the page; one listed with no bullets
    # is a mistake.
    if not spec.experience:
        problems.append("choose bullets for at least one role")
    for sid in spec.experience:
        if sid not in EXPERIENCE_ORDER:
            problems.append(f"unknown role {sid!r} (roles: {', '.join(EXPERIENCE_ORDER)})")
    for sid in EXPERIENCE_ORDER:
        tag = _PLACEHOLDER[sid]
        pat = re.compile(r"( *)\\resumeItemListStart\n(?:.*BULLET_" + tag + r"_\d.*\n)+\s*\\resumeItemListEnd")
        m = pat.search(tex)
        if not m:
            problems.append(f"skeleton has no bullet slots for {sid}")
            continue
        if sid not in spec.experience:
            role = re.compile(r" *\\resumeSubheading\n(?:(?!\\resumeSubheading).)*?" + re.escape(m.group(0)) + r"\n?", re.S)
            tex = role.sub("", tex, count=1)
            continue
        for bid in spec.experience[sid]:
            if not bid.startswith(sid + "."):
                problems.append(f"{bid} does not belong to {sid}")
        lines = [t for t in (_bullet_tex(lib, b, spec, problems, warnings) for b in spec.experience[sid]) if t]
        if not lines:
            problems.append(f"no bullets chosen for {sid}; drop it from experience to leave the role off")
        tex = tex[:m.start()] + _item_list(lines, m.group(1)) + tex[m.end():]

    # projects: keep only the chosen headings, in the chosen order
    proj = re.search(r"(\\section\{Projects\}\n\s*\\resumeSubHeadingListStart\n)(.*?)(\n\s*\\resumeSubHeadingListEnd)",
                     tex, re.S)
    if not proj:
        problems.append("skeleton has no Projects section")
        return tex, problems
    blocks = re.findall(r"( *\\resumeProjectHeading\n.*?\\resumeItemListEnd)", proj.group(2), re.S)
    by_tag = {}
    for blk in blocks:
        m = re.search(r"BULLET_P_([A-Z]+)_\d", blk)
        if m:
            by_tag[m.group(1).lower()] = blk
    chosen = []
    for p in spec.projects:
        blk = by_tag.get(p.id)
        if blk is None:
            problems.append(f"no project heading for {p.id!r} in the skeleton (have: {', '.join(sorted(by_tag))})")
            continue
        for bid in p.bullets:
            if not bid.startswith(p.id + "."):
                problems.append(f"{bid} does not belong to project {p.id}")
        lines = [t for t in (_bullet_tex(lib, b, spec, problems, warnings) for b in p.bullets) if t]
        if p.id in spec.unlinked:
            blk = re.sub(r"\{\\bluelink\{[^}]*\}\{GitHub\}(?: \$\|\$ \\bluelink\{[^}]*\}\{Live Demo\})?\}", "{}", blk, count=1)
        indent = re.search(r"( *)\\resumeItemListStart", blk).group(1)
        blk = re.sub(r" *\\resumeItemListStart.*?\\resumeItemListEnd", lambda _m, ln=lines, ind=indent: _item_list(ln, ind), blk, flags=re.S)
        chosen.append(blk)
    if not chosen:
        problems.append("choose at least one project")
    tex = tex[:proj.start(2)] + "\n".join(chosen) + tex[proj.end(2):]

    # the finished page must pass the same wording rules as a rewrite
    body = tex[tex.find("\\begin{document}"):]
    # check the words a reader sees, not the LaTeX: "replacing a \textbf{5}-person" must match too
    for p in guard.check_phrases(tex_to_text(re.sub(r"(?m)(?<!\\)%.*$", "", body)), page=True):
        problems.append("final page: " + p)
    if "BULLET_" in body:
        problems.append("unfilled placeholder left in the page")
    return tex, problems


# ---------------------------------------------------------------- compile
def pdflatex_path() -> str | None:
    import os
    cand = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs/MiKTeX/miktex/bin/x64/pdflatex.exe"
    if cand.exists():
        return str(cand)
    return shutil.which("pdflatex")


def _text_layer(pdf: Path) -> str:
    tool = shutil.which("pdftotext")
    if not tool:
        return ""
    r = subprocess.run([tool, "-layout", str(pdf), "-"], capture_output=True, timeout=60)
    return r.stdout.decode("utf-8", "replace")


def ats_check(text: str, region: str) -> list[str]:
    """What an applicant tracking system would trip on, read from the PDF text."""
    if not text:
        return ["pdftotext not found: text layer not checked"]
    warns = []
    for need in ("Aakash Shahani", "aakashshahani76@gmail.com", "LinkedIn", "GitHub", "Portfolio"):
        if need not in text:
            warns.append(f"text layer is missing {need!r}")
    if region == "hk" and "Right to work in HK" not in text:
        warns.append("HK resume without 'Right to work in HK'")
    up = text.upper()
    order = [up.find(s) for s in ("EDUCATION", "TECHNICAL SKILLS", "EXPERIENCE", "PROJECTS")]
    if -1 not in order and order != sorted(order):
        warns.append("sections read out of order")
    # anything that extracts as '?' or U+FFFD is a broken symbol, except the bullet
    # marker itself, which pdftotext renders as U+FFFD at the start of a line
    broken = [ln.strip() for ln in text.splitlines()
              if "\ufffd" in ln.strip()[1:] or re.search(r"\w\?|\?\w|\(\s+\d", ln)]
    warns += [f"broken glyph: {ln[:80]}" for ln in broken[:3]]
    return warns


def build(lib: Library, master_text: str, spec: ResumeSpec, out_dir: str | Path,
          name: str = "Aakash_Shahani_Resume") -> BuildResult:
    guard_warnings: list[str] = []
    tex, problems = assemble(lib, master_text, spec, guard_warnings)
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    tex_path = out / f"{name}.tex"
    tex_path.write_text(tex, encoding="utf-8")
    res = BuildResult(ok=False, tex_path=str(tex_path), problems=problems, warnings=guard_warnings)
    if problems:
        return res
    exe = pdflatex_path()
    if not exe:
        res.problems.append("pdflatex not found (install MiKTeX or TeX Live)")
        return res
    # compile in a private temp dir, then move the PDF in: two builds with the same name
    # (or a crashed one) never leave each other's output behind
    with tempfile.TemporaryDirectory() as tmp:
        shutil.copy(tex_path, Path(tmp) / tex_path.name)
        log = ""
        try:
            for _ in range(2):
                r = subprocess.run([exe, "-interaction=nonstopmode", tex_path.name], cwd=tmp,
                                   capture_output=True, timeout=180)
                log = r.stdout.decode("utf-8", "replace")
        except subprocess.TimeoutExpired:
            res.problems.append("pdflatex timed out after 180s (MiKTeX may be waiting to install a package)")
            return res
        # TeX wraps its console output at 79 columns, so a long file name pushes "(1 page"
        # onto the next line: match across the line break
        m = re.search(r"Output written on .*?\((\d+)\s+pages?", log, re.S)
        # nonstopmode writes a PDF past most errors; a page with an error in it is not a resume
        err = re.findall(r"(?m)^! .*$", log)
        if err or not m:
            res.problems.append("LaTeX failed: " + (err[0] if err else "no PDF written"))
            return res
        res.pages = int(m.group(1))
        res.pdf_path = str(out / f"{name}.pdf")
        shutil.move(str(Path(tmp) / f"{name}.pdf"), res.pdf_path)
    if res.pages != 1:
        res.problems.append(f"resume is {res.pages} pages; drop a project bullet, shorten a bullet, "
                            "or set font_size to 10.5pt")
    res.text_layer = _text_layer(Path(res.pdf_path))
    res.warnings += ats_check(res.text_layer, spec.region)
    res.ok = not res.problems
    return res


def bullets_for(lib: Library, ids: list[str]) -> list[Bullet]:
    return [lib.get(i) for i in ids]
