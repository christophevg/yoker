# STANDARDS.md — Yoker Program Technical Standard

> Normative for every yoker-* Python project. Distributed verbatim to every
> project; the program level holds the master copy. Conformance is audited
> from the program level by the project-management tooling.

## 1. Python
- `requires-python = ">=3.11"` — 3.10 is EOL, never a floor
- Test matrix: **3.11, 3.12, 3.13** (tox legs + CI; 3.14 optional, non-gating)
- Development interpreter: **3.13**, pinned by a committed `.python-version` file

## 2. Build & packaging
- Backend: **hatchling**, with explicit src mapping:

  ```toml
  [build-system]
  requires = ["hatchling"]
  build-backend = "hatchling.build"

  [tool.hatch.build.targets.wheel]
  packages = ["src/<package>"]
  ```

- Dev tooling → `[dependency-groups] dev` (pytest, pytest-cov, pytest-asyncio,
  pytest-mock, mypy, types-PyYAML, ruff, tox, tox-uv, build, twine, coveralls)
- `docs` stays an extra in `[project.optional-dependencies]`
- `[tool.uv.sources]` / `[tool.uv.workspace]` are local-dev only — removed before publish
- `uv.lock` committed; all commands run via `uv run` / `uvx`, never bare

## 3. Project layout
- `src/<package>/ · tests/ · docs/ · examples/` · `Makefile · README.md ·
  AGENTS.md · STANDARDS.md · uv.lock · .python-version · .gitignore ·
  .github/workflows/ci.yml`; `SESSION.md` gitignored and never committed
- Separate repos: no uv workspace spanning program projects

## 4. Tooling profile
| Tool | Settings |
|---|---|
| ruff | `line-length 100 · indent-width 2 · target-version py311`; select `E,W,F,I,B,C4,UP` (ignore E501); `known-first-party = ["<package>"]`; format: double quotes, spaces |
| mypy | `python_version 3.11`; `disallow_untyped_defs, disallow_incomplete_defs, check_untyped_defs, disallow_untyped_decorators, no_implicit_optional, warn_return_any, warn_redundant_casts, warn_unused_ignores, warn_unused_configs, warn_no_return, strict_equality` |
| pytest | `testpaths = ["tests"] · asyncio_mode = "auto" · coverage on src, branch=true` |
| tox | legs py311/py312/py313, runner `uv-venv-lock-runner` |

## 5. Makefile contract
| Target | Requirement |
|---|---|
| `env-dev`, `env-run`, `install-pythons` | required |
| `test` (supports `TEST=file\|file:test`), `test-cov`, `test-all` | required |
| `format`, `format-check`, `lint`, `typecheck` | required |
| `check` | = `format-check + lint + typecheck + test` |
| `run` | required for app projects; libraries omit |
| `docs`, `docs-view` | required when `docs/` exists |
| `build`, `pre-publish`, `publish`, `clean`, `clean-all` | required |
| `help` | required **and the default target** |

Rules: `format-check` is verify-only and never invokes `format`; `check` never
mutates code (CI-compatible); the utility include `-include ~/.yoker/Makefile`
is optional — every project must work fully without it.

## 6. CI
- Jobs: `test` (matrix 3.11–3.13 × OS-ubuntu/macos; Coveralls upload once) ·
  `lint` (ruff + `ruff format --check`) · `typecheck` (mypy)
- `astral-sh/setup-uv@v8.2.0`; `uv sync --frozen --all-extras`
- Triggers: push to `master` + `pull_request` + `workflow_dispatch`
- CI runs verify-only targets only — never `make check`/`make format`

## 7. Conformance checklist (program-level audit = grep per project)
- [ ] local `STANDARDS.md` identical to master copy
- [ ] `requires-python = ">=3.11"`
- [ ] `build-backend = "hatchling.build"` with explicit wheel mapping
- [ ] dev tools in `[dependency-groups]`, not `[project.optional-dependencies]`
- [ ] Makefile has `help` as default target
- [ ] Makefile: `format-check` does not invoke `format`
- [ ] CI matrix `["3.11", "3.12", "3.13"]`; `uv sync --frozen --all-extras`
- [ ] `.python-version` contains `3.13`
