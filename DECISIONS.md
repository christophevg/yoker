# DECISIONS.md — Yoker Program Decision Log

> Consolidated register of program-level rulings (recorded 2026-12-25,
> stage-setting + refinement session). Each entry states the current truth.
> New rulings are appended as new entries; when a ruling changes an existing
> one, the log is re-consolidated so entries always reflect present state.

## Register

**DEC-01 — Program level, records, and repo home.**
All yoker-* repos live under `~/Workspace/agentic/yoker`. Program
management is agent-based at this level; project level exposes clean,
consolidation-ready info (see DEC-07). The program level keeps **no git
repository today** (single source of project truth lives in the projects);
its records are local files: `STANDARDS.md` (master), `ECOSYSTEM.md`,
`DECISIONS.md` (this log), `SESSION.md`. The repurposed `yoker` repo is
earmarked as the eventual program-level home once the aggregator exists
(DEC-08).

**DEC-02 — Program-management goal.**
A program-management agent that (1) discusses program-level topics with
the owner and constructs workorders for projects (DEC-07), and (2) tracks
project progress and provides a consolidated program overview at all times.

**DEC-03 — Backlog: GitHub issues, JIT migration.**
All feature/backlog tasks live as **GitHub issues** in each project —
never in TODO.md files. Issue body format: Problem · Proposal ·
Acceptance · Priority; labels: `backlog`, `workorder`, `bug`,
`decision-needed`, `prio:high|med|low`. Migration from TODO.md is **JIT**:
when a project enters scope for new feature work, first migrate its open
TODO backlog to issues (preserving `Origin:` traceability), then proceed
with the relevant issue. Never bulk-migrate upfront; TODO.md retires per
project at its migration. (yoker-core's 60 open items migrate this way.)

**DEC-04 — Tooling homes.**
New program- AND project-management agents/skills are built in `../c4`.
C4 is a **generic** collection — no yoker-specific content there. C3
(`../c3`) is inspiration/legacy reference and hosts the `~/.yoker/Makefile`
utility (via symlink). Yoker-specific standards are **distributed to
projects as local files** (the STANDARDS.md pattern), never shared into c4.

**DEC-05 — Technical standard.**
One normative `STANDARDS.md`, mastered at the program level, copied
verbatim into every yoker-* Python project (copy lands in each project's
wave conformance pass). Content: Python floor `>=3.11` (3.10 EOL); test
matrix 3.11/3.12/3.13; dev interpreter 3.13 via committed `.python-version`;
standard ruff/mypy/pytest/tox profile; uniform src-`layout`; Makefile
contract (`help` as required default target, verify-only `format-check`,
`check` never mutates); CI shape (frozen sync, matrix, verify-only);
machine-checkable conformance checklist audited from the program level.

**DEC-06 — Build backend: hatchling.**
Hatchling is the program build backend until a compelling reason to change
surfaces (explicitly: no `uv_build` migration now). yoker-memory's
`uv_build` is a deviation to align at its wave, not a precedent.

**DEC-07 — Information contract.**
(1) Every project AGENTS.md follows the fixed content model: Positioning ·
Ecosystem ties · Standards pointer · Runbook · Management. (2) Workorders
are GitHub issues in the **target project**, labeled `workorder`, carrying
**Agreed-in** (link to the ruling/discussion) and **Scope boundary**
fields; a workorder closes with a done-report comment (what changed,
commit hash, issue refs) — that comment is the program-level consolidation
datum. (3) Program status signals per project (read-only, no project-side
changes): git state/branch/tags, issues by label, CI health, SESSION.md,
STANDARDS conformance audit.

**DEC-08 — Distribution topology & staged migration.**
GitHub: new repo **`christophevg/yoker-core`** (the yoker-core project's
remote; both `yoker` and `yoker-core` currently carry the same master).
Sequence, without breaking anything:
1. **yoker-core dist debut**: publish dist **`yoker-core` at 0.14.0** with
   the monolith content **plus all pending new features** (full feature
   release). Import package stays `yoker` (wheel maps `src/yoker`);
   console script `yoker` unchanged (DEC-09); satellites' local-dev
   `[tool.uv.sources]` repointed in the same step.
2. **Aggregator switch**: the `yoker` repo is emptied and republished as
   the top-level aggregating package — metadata + dependency declaration
   only, **no python import package** (site-packages collision rule), **no
   console script of its own**; depends on `yoker-core` with pin per
   DEC-11 and forwards core extras (`yoker[dev]` → `yoker-core[dev]`
   self-extra). Released as `yoker` **0.14.0** — `uvx yoker` behaves
   identically.
3. **Extraction pattern**: every later extraction from yoker-core into a
   satellite (`yoker-cli`, …) repeats the same shrink-publish-pin pattern
   in its own release wave. The extracted app project — owner leans to
   **`yoker-cli`** (final name pending; gates only the extraction wave,
   DEC-12 W3) — provides the `yoker` console script thereafter; the
   aggregator's default `yoker-cli` dependency is deprecated later in
   favor of `yoker[cli]`; ecosystem instructions migrate
   `uvx yoker` → `uvx yoker-cli` in that wave.

**DEC-09 — Console-script handover.**
yoker-core keeps `yoker = "yoker.__main__:main"` until the app extraction;
the wrapper never declares its own script (behavior rides core's code in
the same environment). At extraction, the app package provides
`yoker = "yoker_cli.__main__:main"` and yoker-core drops its script **in
the same release wave** — at most one dist declares the `yoker` script at
any time. `python -m yoker` keeps working throughout (comes from core's
import package).

**DEC-10 — Shared `yoker.*` namespace (mixed model).**
All satellites place their code under `yoker.<satellite>` portions:
- yoker-core alone ships `yoker/__init__.py` (full public API, unchanged)
  hardened with `pkgutil.extend_path(__path__, __name__)`.
- Satellite dists ship portions (wheel `yoker/<sat>/…`, hatchling
  `packages = ["src/yoker/<sat>"]`) and **never** a `yoker/__init__.py`.
- Path-ownership rule: every filesystem path under `yoker/` is owned by
  exactly one dist (machine-auditable via wheel listings).
- Satellite public APIs expose under their portion (`from yoker.test import
  evaluate`); the aggregator adds no re-export code.
- Documented, deliberate deviation from strict PEP 420 — justified by the
  aggregator-mediated release sequencing (all satellites depend on core's
  dist; the namespace is program infrastructure).
- Today's flat `yoker_*` import packages migrate to portions in their own
  waves; demo packages' namespace style is decided in W2 (DEC-12).

**DEC-11 — Version strategy.**
yoker-core sets the major+minor SDK cadence. Both dists enter in
**lock-step at 0.14.0**; the aggregator pins `yoker-core ~= X.Y.0` so core
patch releases flow to users **without** aggregator releases; only core
minor bumps trigger a matching aggregator minor release. Satellites are
pinned **floor-only** in the aggregator and version independently; pip's
resolver composes satellite floors against the aggregator's core pin to a
mutually consistent set. Breaking changes ride minor bumps (pre-1.0
regime).

**DEC-12 — Work order (per-package waves).**
Instruction hygiene (AGENTS.md etc.) rides each project's own wave;
TODO→issues migration is JIT (DEC-03); program tooling in c4 is built
alongside as waves demand it.
- **W1 — core+yoker switch, release 0.14.0 (both dists)**: yoker-core
  dist debut with all pending new features (DEC-08); then the aggregator
  migration; no bulk TODO migration in W1.
- **W2 — demo packages**: yoker-assistant · yoker-writing-assistant
  (published, reference/demo role, **not** satellites): standard
  conformance, AGENTS.md, JIT TODO migration, namespace decision
  (DEC-10).
- **W3 — first real satellite: yoker-cli extraction** → `yoker` 0.14.1;
  script handover per DEC-09; naming decision gates this wave only.
- **W4 — yoker-test** (not yet published — clean slate) **+ yoker-memory**.
- **W5 — integrations & ideas**: yoker-chat fate (repurpose as roomz
  bridge OR deprecate — both open) · yoker-dashboard · yoker-macos-app ·
  yoker-ios-app scoping (gated by the shared-instance/API discussion Ⓓ3).
  Also W5+ (docs): per DEC-19, each project maintains its own RTD site;
  the `yoker` umbrella runs a small program site (positioning + dispatch
  links); the RTD project's git binding moves at that wave.

**DEC-19 — Documentation topology: per-project RTD sites + program
front door.** Each project (yoker-core first, satellites as they earn
docs) maintains its **own** Read-the-Docs site next to its code — doc
changes ride feature PRs (strongest anti-drift property). The `yoker`
umbrella maintains a small program-level site: positioning, ecosystem
dispatch links to each sub-project's RTD site, program records rendered
for browsing. Consequences: at that wave the RTD project's **git binding
moves** to `christophevg/yoker` (the currently-bound monolith site
silently tracks the repurposed repo until then — flagged check in
ECOSYSTEM.md); yoker-core's `docs/` content stays until a wave moves
site-level concerns; alternatives A (docs into umbrella), B (separate
yoker-docs repo — rejected: A's costs at a second remove), and C
(in-umbrella aggregation build) were weighed and passed over.

**DEC-13 — Extract examples & demos to a separate repository.**
Owner ruling: the demo/examples content currently living inside yoker-core
(`examples/` incl. the `yoker-plugin-demo` workspace plugin, `demos/`
screenshot scripts, related media/scripts) moves to its own repository —
`yoker-examples` or `yoker-demos` (name pending owner decision). Until then,
work on that content is minimized: in sub-wave A only the *required* dep
repoint (`yoker>=0.4.0` → `yoker-core>=0.14.0`, forced by the dist rename's
workspace resolution, plus metadata/URL/floor conformance already applied)
is applied; further refinement is deferred to the extraction wave. Consequence to resolve at extraction: after leaving
yoker-core, the demo plugin must become a **published package** (or a
workspace-independent path dep), since core's pipeline-hooks tests exercise
functionality through it. Placement in the work order: pending owner call
(lean folded into W2 as an added item, or a dedicated mini-wave on W1's
tail — before W2's conformance pass touches core-adjacent projects).


**DEC-20 — W2 namespace ruling + execution mode.** (1) Demo packages
(yoker-assistant, yoker-writing-assistant) KEEP their flat import names
(`yoker_assistant`, `yoker_writing_assistant`) — the `yoker.*` portions
model (DEC-10) applies to satellites installed alongside the SDK (W3+:
yoker-cli, yoker-test, yoker-memory), not to standalone demos/plugins
that call into yoker as SDK; consistent with existing flat plugin names
(pkgq, yoker-plugin-demo). DEC-10's demo-package question resolves to
"no migration wave needed"; reversible at W3 if satellite adoption
suggests otherwise. (2) W2 executes as two dispatched one-shot agents,
one per demo package, running the conformance checklist (verbatim
STANDARDS.md copy, pyproject/Makefile/CI conformance, `.python-version`,
AGENTS.md content model per DEC-07) plus JIT TODO→issues migration for
yoker-assistant per DEC-03 (writing-assistant has no TODO). No version
bumps, no CHANGELOG edits, no push, no publish — commits stay local for
owner push.

**DEC-21 — Command router & console-script handover (executed 0.14.1).**
Trigger: `uvx yoker` warned "executable named `yoker` … available via the
**namespaced** registration (`yoker cli chat`, not flat); muscle memory
carries no compat duty; shortcut lifecycle: for 0.14.x `uvx yoker` stays
the old shortcut for `yoker chat`, replaced at 0.15.0 by `yoker cli` →
`yoker cli chat`. Architecture (adopts the split-analysis router design;
yoker-test's P3.1–P3.3 consumed here, P3.4–P3.6 remain):
- yoker-core: `CommandSpec` + `PluginManifest.commands`/`config_sections`;
  router in `yoker/cli/router.py`; thin `yoker/__main__` wiring core built-ins
  (chat default, run/loop/inspect/init/config/container) + `version`/`help`
  builtins; discovery over installed yoker-prefixed dists' manifests, names
  auto-derived from dist name (`yoker-cli` → `cli`), explicit wins, unique-path
  collision warnings; known-provider install hints for absent namespaces.
- Script handover executed EARLY (DEC-09 mechanics unchanged): yoker-core
  drops `[project.scripts] yoker` in 0.14.1; the aggregator (yoker 0.14.1)
  declares `yoker = "yoker.__main__:main"` — one declarer at all times,
  `uvx yoker` silent.
- W3 renumber: extraction releases yoker 0.14.2 (was 0.14.1 in DEC-12).
- Bonus: DEC-08.3's `uvx yoker`→`uvx yoker-cli` instruction migration is
  obsolete — `uvx yoker` remains the eternal top-level entry.

**DEC-22 — Pop-and-delegate dispatcher: the umbrella ships code (executed
0.15.0).** The 0.14.1 stopgap (core-side router + `yoker.__main__:main`
script) is superseded. The umbrella owns only the entry surface now:
- Architecture: the umbrella ships **exactly one import-light module**
  (`src/yoker_dispatch/__main__.py`, version/help/dispatch — builtins
  `version`/`help`; bare `yoker` = help, DEC-21's bare-chat shortcut died
  on schedule) and **resolves no handlers itself**. It **pops** the
  namespace token from `sys.argv` and calls the provider's
  import-light `main()`, which reads argv as if its own script had been
  invoked (prototype-validated, 2026-12-27).
- **Installation IS registration**: satellite pyprojects declare
  ``[project.entry-points."yoker.commands"]`` (name = namespace the user
  types, e.g. ``cli``; value = module carrying ``main()``); optional
  per-namespace help summaries in the sibling
  ``yoker.commands_summaries`` group point at **import-free top-level
  constant modules** (``_yoker_core_meta`` / ``_yoker_cli_meta``) so help
  never initializes a framework; falls back to the dist Summary.
- Namespace ruling: the dispatcher lives in the **`yoker_dispatch`**
  import package — NOT `yoker` — so the umbrella's files never overlap
  yoker-core's `site-packages/yoker/` tree; `yoker/__init__.py` /
  `yoker/__main__.py` stay core-owned. DEC-10's shared-namespace mixed
  model is superseded for the entry surface; `python -m` entry is
  `yoker_dispatch` (DEC-09's `python -m yoker` item superseded).
- Core strip (0.15.0): yoker-core drops the router + app layer
  (`yoker/cli/*`, `yoker/ui/*`, `__main__`) — a pure SDK; its
  single-command namespaces (`inspect`/`init`/`config`/`container`)
  dispatch identically via config-only `main()`s in `yoker/commands/`.
- Console script: exactly one declarer at all times (DEC-09 unchanged);
  since 0.15.0 that declarer is the umbrella:
  `yoker = "yoker_dispatch.__main__:main"`.
- KNOWN_PROVIDERS: a deliberately static `namespace → dist` hint map in
  the dispatcher (entry points cannot enumerate absence) — kept tiny,
  flagged as the one rot-prone wart.

**DEC-23 — Examples & demos extracted to `yoker-examples`.** The demo
content from yoker-core (`examples/`, screenshot/demo scripts, media) is
extracted into the sibling repo/folder `yoker-examples` (a read-and-run
project, never imported as a package — `uv package = false`, wheel
`bypass-selection`; it depends on the full user chain via
`yoker[cli]>=0.15`). yoker-core's demo-dependent tests now run against a
**synthetic fixture plugin** (`tests/fixtures/plugins/synthetic/`). The
separate `yoker-plugin-demo` workspace plugin is folded into
`yoker-examples`' own plugin demo content. Resolves DEC-13
(extraction committed in yoker-core `0b2dcdb`, executed DEC-22 wave).
