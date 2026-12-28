# Changelog

All notable changes to this package will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/).

## 0.15.0 — 2026-12-27

### Changed
- **The umbrella ships code: the pop-and-delegate command dispatcher**
  (DEC-22). Import package `yoker_dispatch` — exactly one import-light
  module (`__main__.py`); zero overlap with yoker-core's `site-packages/yoker/`
  tree. Owns the `yoker` console script (`yoker_dispatch.__main__:main`);
  the 0.14.1 core-resolved wiring (`yoker.__main__:main`) is superseded.
- **Dispatch is entry-point based — installation IS registration**
  (DEC-22, superseding 0.14.1's manifest/CommandSpec router): providers
  register via `[project.entry-points."yoker.commands"]`; the dispatcher
  pops the namespace token and calls the provider's `main()`.
- Bare `yoker` now shows help — the 0.14.x bare-chat shortcut died on
  schedule (DEC-21 lifecycle).
- **Command surface changes**: `yoker cli chat|run|loop` now come from the
  extracted `yoker-cli` satellite; yoker-core 0.15.0 stripped its router
  and app layer and is a pure SDK (config-only commands `inspect`,
  `init`, `config`, `container` remain, dispatched via the same
  entry-point mechanism).

### Added
- **`yoker[cli]` extra** — satellites as optional dependencies, keyed by
  dispatcher namespace, ready-only rule (today `cli` alone: `yoker-cli`).
- `[tool.uv.sources]` mappings in pyproject are permanent (owner decision);
  `make build` runs `uv build --no-sources` (publish-safe).
- Per-namespace help summaries via the `yoker.commands_summaries`
  entry-point group — import-free top-level constant modules
  (`_yoker_core_meta` / `_yoker_cli_meta`); falls back to the dist Summary.

## 0.14.1 — 2026-12-26

> Superseded in 0.15.0: the console script now resolves into this
> package's own dispatcher, and the manifest/CommandSpec router gave way
> to entry-point-based registration (DEC-22). Kept for history.

### Added
- **The `yoker` console script is now declared by this package** (DEC-21):
  the script resolves into yoker-core's `yoker.__main__:main` (always
  co-installed). `uvx yoker` no longer warns that the executable comes
  from a dependency.
- **Command router** (shipped in yoker-core 0.14.1): `yoker version` and
  `yoker help` are stable built-ins; packages register additional
  commands via their plugin manifest (`CommandSpec`), namespaced by
  default (`yoker-cli` → `yoker cli …`). The flat 0.14.x layout and the
  bare-`yoker`→chat shortcut remain until 0.15.0 (DEC-21 lifecycle).

## 0.14.0 — 2026-12-25

### Changed
- **The `yoker` distribution becomes the top-level aggregating package**:
  it no longer contains the framework's source. Installing `yoker` installs
  `yoker-core ~= 0.14.0` — a transparent, name-based pass-through. The
  import package (`yoker`), console script (`yoker` — provided by
  yoker-core), and user-visible behavior are unchanged; `uvx yoker` works
  exactly as before.
- This repository is repurposed as the **program-management home** for the
  yoker ecosystem (ecosystem map, standards master, decision log).

### Added
- Extras forwarding: `yoker[docs]` and `yoker[magic]` resolve into the
  corresponding yoker-core extras. Satellite extras will follow as
  satellites are extracted.

## Historical note

Versions up to and including 0.13.0 were the SDK's monolithic releases
(history preserved in this repository's git log and in the
[yoker-core](https://github.com/christophevg/yoker-core) fork).
