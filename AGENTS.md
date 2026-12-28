# AGENTS.md — yoker program level

## Positioning

This repository is the **yoker ecosystem's program level** and home of the
**top-level `yoker` package**: installing `yoker` still resolves to the SDK
(`yoker-core`, lock-step-minor pin per DEC-11 — see pyproject for the current
pin), but since DEC-22 the package is no longer metadata-only — it ships the
**pop-and-delegate command dispatcher** (`src/yoker_dispatch/__main__.py`)
and owns the `yoker` console script (`yoker_dispatch.__main__:main`). The
dispatcher lives in its own `yoker_dispatch` import namespace — zero overlap
with yoker-core's `site-packages/yoker/` tree; `yoker/__init__.py` /
`yoker/__main__.py` stay core-owned. Satellite commands register via the
`yoker.commands` entry-point group: installation is registration (e.g.
`yoker cli …` ships from `yoker-cli`).

## Ecosystem ties

- Depends on: `yoker-core` (the SDK's development home); extras `docs`/
  `magic` forwarded.
- Satellites as optional deps, keyed by dispatcher namespace, ready-only
  rule — today `yoker[cli]` → `yoker-cli` alone; test/memory ride their own
  waves. Local dev resolves via `[tool.uv.sources]` sibling mappings
  (permanent, publish-safe by owner decision; build runs `uv build
  --no-sources`).
- Subprojects live as folders inside this repository's working tree
  (`~/Workspace/agentic/yoker/<folder>/`), each an independently
  versioning, gitignored standalone repo:
  - `yoker-core/` — the SDK's development home
  - `yoker-cli/` — published satellite; provides the `yoker cli …` command
  - demos (not satellites): `yoker-assistant/`, `yoker-writing-assistant/`,
    `yoker-examples/`, `yoker-plugin-demo/`
  - satellites-in-waiting: `yoker-test/`, `yoker-memory/`, `yoker-chat/`
    (paused on `feature/136-dependency-upgrade`)
  - website: `yoker.dev/`

  Authoritative map: `ECOSYSTEM.md`.

## Standards

- Conform to `STANDARDS.md` (master copy here; projects carry verbatim
  copies, audited from here).
- The umbrella now carries code (the dispatcher): `check` = ruff +
  dispatcher tests; `test-all` = full tox matrix (py311–313). By-design
  deviations: no `typecheck`/mypy target, ruff via `uvx`.
- The wheel carries exactly `dist-info` +
  `yoker_dispatch/{__init__,__main}.py` — enforced by `make verify-wheel`
  and `pre-publish`'s exact-file-set guard.
- Backlog lives in GitHub issues (JIT migration, DEC-03); no TODO.md here.

## Runbook

| Task | Target |
|---|---|
| Set up | `make env-dev` (`uv sync --all-extras`) |
| Quality checks | `make check` (ruff + dispatcher tests) |
| Test matrix | `make test-all` (tox) |
| Build | `make build` / audit with `make verify-wheel` |
| Docs site | `make docs` / `make docs-view` (DEC-19 program front door) |
| Publish | `make publish` (owner-gated; `make publish-test` for TestPyPI) |
| Workspace | `make status` / `make sanity` / `make push` (gitignored Makefile.local helpers) |

## Management

- Git: `christophevg/yoker` (master). Issues: GitHub issues on this repo.
- Program records: `STANDARDS.md` (master), `ECOSYSTEM.md`, `DECISIONS.md`,
  `CHANGELOG.md` (all tracked); `SESSION.md`, `Makefile.local`, `yoker.toml`
  gitignored.
- Docs: `docs/` Sphinx site (index/dispatch/ecosystem/program) + root
  `.readthedocs.yaml`.
