# Context and durable state

## Repository as source of truth

Agent-readable context belongs in versioned files close to the work. Chat is coordination, not durable state.

Keep `AGENTS.md` short. It should point to commands, architecture, constraints and current contracts rather than duplicate every document.

### What the evidence says about context files

Results are mixed, so treat a context file as a cost to justify, not as free quality:

- Gloaguen et al. (arXiv:2602.11988, Feb 2026) report that repository context files tended to lower task success while raising inference cost by more than 20%.
- REAP (arXiv:2604.01527, Apr 2026) reports a 6.4-point gain with a basic harness and no gain with an advanced one, at roughly 32% more latency.

Working rule: write by hand only what the agent cannot discover from the repository (non-obvious commands, constraints, prohibited actions). Do not auto-generate an overview of the codebase. Remove a line when dropping it changes nothing in your own evals.

## Progressive disclosure

Load in this order:

1. root instructions and current run contract;
2. task and directly linked requirements;
3. affected code/tests/configuration;
4. architecture or decision records only when needed;
5. recent Git history or logs when they answer the current question.

Do not preload the entire repository brain.

## Checkpoints and snapshots

Checkpoint after a task reaches a stable sensor result, before risky migration and before context reset. Record commit/ref, task states, evidence paths and known blind spots.

A snapshot is recoverable only when another agent can reconstruct state from it.

## Re-anchoring

Re-anchor when the agent forgets scope, contradicts a decision, recreates excluded work, loses the data model or cannot explain the current task.

Reload the run contract, task, linked requirements and current diff. Restate what remains. Do not continue piling prompts onto a drifted model.

## Documentation garbage collection

Old plans, duplicate truths and stale instructions increase error. Periodically:

- identify canonical files;
- archive or delete superseded state;
- update links;
- remove completed temporary contracts;
- test that documented commands still work;
- keep historical records clearly non-normative.
