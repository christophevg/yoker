# AGENTS.md — yoker program level

## Positioning

This repository is the **yoker ecosystem's program level** and home of the
**top-level `yoker` package** — an aggregating, name-based pass-through:
`pip install yoker` / `uvx yoker` resolve to the actual SDK published from
the [yoker-core](https://github.com/christophevg/yoker-core) fork
(`yoker-core ~= 0.14.0` pin). It carries no source code and no console
script (DEC-08/DDEC-09 of the decision log).

## Ecosystem ties

- Depends on: `yoker-core` (the SDK's development home; extras forwarded).
- Satellites (`yoker-test`, `yoker-assistant`, `yoker-writing-assistant`,
  `yoker-memory`, `yoker-chat`) live in sibling folders here; each is its
  own repository, gitignored at this level, and versions independently.
- The framework's code history continues in yoker-core; this repo's history
  from 0.14.0 onward documents the aggregator + program decisions.

## Standards

- Conform to `STANDARDS.md` (this repo carries the master copy; projects
  carry verbatim copies, audited from here).
- Deviations for this aggregator are by-design and recorded: **no**
  `test`/`format`/`typecheck` targets (no code to test — packaging-only
  Makefile contract), enforced by `pre-publish`'s no-`src/` guard.
- Backlog lives in GitHub issues (JIT migration, DEC-03); no TODO.md here.

## Runbook

| Task | Target |
|---|---|
| Set up | `make env-dev` |
| Lint | `make check` (format-check only — no code) |
| Build | `make build` / inspect with `make verify-wheel` |
| Publish | `make publish` (runs pre-publish checks; owner-gated) |
| Wheel audit | `make verify-wheel` — must list **only** dist-info, no import package |

## Management

- Git: `christophevg/yoker` (master). Issues: GitHub issues on this repo.
- Program records: `STANDARDS.md` (master), `ECOSYSTEM.md`, `DECISIONS.md`
  (all tracked); `SESSION.md` gitignored.
