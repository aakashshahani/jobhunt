# Backlog (from the Dec 8 2026 reviews)

## Doing now
- [x] Pre-ranker with no LLM: title family weight (AI / FDE / backend up; civil, sales, lab down),
      keyword coverage against the base resume, entry-level signal, Java/.NET-only penalty.
      Briefing sorted by it; record_fit overrides it.
- [x] Title filter: allow "associate solutions architect", "solutions engineer", "consulting
      engineer", "forward deployed" before the exclude terms run.
- [x] Guard: "15k" / "2 million" / spelled-out numbers / "tripled"; a technology check (a
      technical keyword in a rewording must be in the source bullet or the skills block).
- [ ] Evaluation harness: label exports for the red-flag scanner, title-filter recall, guard
      catch rate on adversarial rewrites (runs with no labels), fit agreement. README table.
- [ ] Applications: events table instead of regexing notes; elicitation to confirm 'applied';
      record which resume PDF was sent.
- [ ] MCP depth: tool annotations (done), completions for job keys / bullet ids, resource templates.
- [ ] Cut paid-key paths that never run (llm.py, score.py LLM part, outreach.py, prepare.py,
      contacts.py, tailor.py's LLM fill); move fetch_jd_text into its own module.
- [ ] Briefing: one ranked table instead of 400 lines of empty fields.
- [ ] README opening per the review; demo GIF later.

## Later
- Outreach and cover letters through the same guard (draft_context + check_message + prompts).
- Region-gate the US/H-1B data and step.
- Distinctive repo name (another "job-hunt-mcp" exists).

## Competitive notes
- santifer/career-ops (~87k stars): Claude Code skills, A-F scoring, tracker, outreach, and it
  already blocks CV numbers not in the sources. jobhunt's difference: resumes only from bullet ids
  (structural), a typed MCP server any client can use, filters with quoted evidence + audit file,
  HK specifics, and (once the eval harness exists) published eval numbers.
- JobSpy MCP servers are thin search wrappers. yashnooka401/job-hunt-mcp: confirm-before-write,
  read-only mode, redacted tool-call audit log.
