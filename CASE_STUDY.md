# jobhunt: case study

Code: this repository. Built for my own search for US and Hong Kong new-grad roles in software, AI/ML and data. I am the only user.

## The decision it supports

Every morning: which of today's postings are worth applying to, and what is the strongest one-page resume for each, given that I need visa sponsorship in the US and do not speak Cantonese. By hand that meant opening hundreds of postings to find the one sentence that rules a job out ("must be authorized to work without sponsorship", "Cantonese required", "5+ years"), and rewriting bullets for each application without overstating anything.

## One technical tradeoff: no API key, the connected model does the reasoning

The judgement calls (is this a fit, which bullets match, how to word them) need a language model. Instead of paying for an API key, the pipeline is exposed as an MCP server and whichever Claude client is connected does the reasoning through tools, writing its results back.

What that buys: $0 in API spend, and the model I already use can read the queue, score jobs and build resumes in one conversation.

What it costs: nothing runs without a person in a Claude session, so triage is not automatic overnight; the reasoning is only as good as the connected model; and the server cannot call a second, independent model to check the first one. The claim guard's meaning check is therefore the same model reviewing its own rewording, which is weaker than the rule layer (see the README's Limits).

## Where the model sits, and what code decides

The model scores fit, picks bullets and proposes rewordings. Code decides:

- **What gets filtered.** Sourcing, de-duplication, freshness and seniority filters, and the red-flag scan are rules, and every drop keeps the sentence that caused it (`jobhunt://filtered`).
- **What a resume may say.** `build_resume` takes bullet ids from a hand-checked library, not free text. Rewordings pass `guard.py`: no number, quantity word, technology, name or claim word ("led", "production", "customers") that the source bullets do not contain; banned wording rejected; retired bullets refused.
- **The page count.** The PDF is compiled and rejected unless it is exactly one page, and its text layer is checked the way an applicant tracking system reads it.
- **What counts as applied.** 'applied' and 'referral_sent' take a second, separately allowed call (`confirm_status`).
- **What the model reads as instructions.** Employer text arrives inside nonce fences and is described to the model as data.

## Measured results

| What | Result | How |
|---|---|---|
| One refresh, Dec 7 2026, Hong Kong | 4,770 postings from 3 job sites and 28 company boards in 91 seconds; filters kept 97; the red-flag scan dropped 43 with the triggering sentence; 54 new jobs queued | `docs/demo-2026-12-07/` run log |
| That session's triage | three title-level matches dropped on quoted evidence (language, 3+ years of agent work, 5-10+ years); six scored; two shortlisted (92 and 74) | README "A real run" |
| Guard on a real build | first resume came back at 2 pages and was rejected; after two bullets were shortened it compiled to one page with every number traceable | same session |
| API spend | $0: the pipeline needs no keys, and `refresh_jobs` never loads `.env`, so a paid source cannot switch on from Claude | design, checked in `mcp_server.py` |
| Tests | 212 passing, including the MCP tools driven through an in-memory client session | `pytest`, CI on Python 3.11 to 3.13 |

## Not measured

- Response or interview rate attributable to the tool. The tracker counts the funnel, but there is no comparison against applying without it.
- How well the second layer (the model answering the review question) catches what the rules miss.
- Whether the red-flag scan drops jobs it should have kept, beyond spot checks of `jobhunt://filtered`.

## Limits

Job boards change their markup and rate-limit scrapers, so sources fail and are reported as failed rather than empty. The fence and the two-step status are defenses against a model being steered by a posting; they are not a sandbox, and a client that allows every tool without asking removes the second step.
