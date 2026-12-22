# ADR 2: A number keeps the condition its source puts on it

**Status:** accepted, December 2026. Extends [ADR 1](0001-guard-compares-measures.md).

## Context

"1,500 rows per second in a load test" could become "1,500 rows per second" and pass. Every word left is true, but the claim is bigger. ADR 1 listed this as a known miss.

## Decision

A short list of conditions that shrink a claim: load test, test set, simulation, synthetic data, backtest, prototype. A condition belongs to the numbers in its own clause of the source. If a rewording uses one of those numbers and does not mention the condition, it is rejected with a message naming what to add. A rewording that leaves the number out may drop the condition.

"Held out" is not on the list. It makes a score stronger, so leaving it out does not overstate anything.

## Results

16 cases were written before the rule. It was scored once: 8 of 8 overstated rewordings caught (0 before), 0 of 8 honest ones blocked. The earlier "fresh" cases went from 16 to 18 of 24, but those had been seen by then, so the README keeps 16. The cases and the rule have the same author, so expect worse on real text.

## Limits

- A condition not on the list passes.
- A clause ends at a comma, a semicolon or "and". A condition that covers two clauses protects only its own.
