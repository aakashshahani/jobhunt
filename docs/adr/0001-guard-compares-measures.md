# ADR 1: The claim guard compares what a number measures

**Status:** accepted, December 2026

## Context

The guard checked that every number in a rewording appears in its source. It did not check what the number was attached to. "p50 latency from 343 ms" could become "p99 latency from 343 s" and pass. On 35 overstated rewordings written for this purpose, it caught 5.

## Decision

Compare each number together with its unit, and compare rates ("per month"), statistics ("p50"), metrics ("latency") and the order of "from A to B" with the source. Add more claim words, such as "deployed", "live" and "distributed". Measure the result with `evals/guard_eval.py`.

## Alternatives

- **Ask a model to judge every rewording.** It would understand meaning, but it adds cost, varies between runs, and here it would be the same model checking its own work. The review question already does this as a second layer.
- **Allow no rewording.** Safe, but it removes the reason to tailor a resume.

## Result

| Cases | Before | After |
|---|---|---|
| Used while writing the rules | 2 of 11 caught | 11 of 11 |
| Scored once, after the rules were final | 3 of 24 caught | 16 of 24 |
| Honest rewordings wrongly blocked | 1 of 21 | 1 of 21 |

The cases are few, invented, and written by the same author as the rules, so treat the second row as a rough guide.

## Still missed

- Two facts with the same unit swapped with each other, or both stated without a unit ("64 rows per second, 1,500 tests").
- A dropped caveat ("in a load test").
- A changed subject ("storage cost" for "query time").
- Claims with no number or listed word ("from scratch", "across the company").
