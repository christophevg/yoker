# ECOSYSTEM.md — Yoker Program Overview

> Program-level living document, held at the umbrella today (no git repo
> yet — the single source of truth for project facts lives in the projects).
> Once the aggregator exists, the program level moves into the repurposed
> `yoker` repo, together with the aggregator package (DEC-01, DEC-08.2).
> Updated whenever the map, inventory, or decision points change.

## 1. The map

```
┌─ PROGRAM LEVEL ─ /Users/xtof/Workspace/agentic/yoker (no repo YET —
│    earmarked: repurposed `yoker` repo becomes this level's home,
│    together with the aggregator package, once it exists — DEC-01/08)
│    program-management agent + skills (to be built in ../c4)
│    consolidates: status, GitHub issues, STANDARDS conformance, CI health
│    records: STANDARDS.md (master) · ECOSYSTEM.md · DECISIONS.md · SESSION.md
├─ CORE ─ yoker-core  (github.com/christophevg/yoker-core — NEW repo)
│    PyPI stays "yoker"; strip to pure SDK; move app functionality out
├─ PLUGINS / SATELLITES (separate repos; become optional deps/extras)
│    yoker-test (0.1.0, eval framework — split testbed per D23)
│    yoker-assistant (0.2.0) · yoker-writing-assistant (0.1.5)
│    yoker-memory (0.1.0, initial setup only — build designed, next major item)
├─ APPS & INTEGRATIONS
│    🧰 yoker-chat (0.1.0) — today: roomz bridge, paused on
│       feature/136-dependency-upgrade; scope will move to yoker-bridge
│    💭 extracted chat/CLI apps home (yoker-cli? — name to decide)  Ⓓ1
│    💭 yoker-bridge   — roomz bridge successor                     Ⓓ4
│    💭 yoker-dashboard — displays streaming agent output           Ⓓ3
│    💭 yoker-macos    — quick one-off chats from the Mac           Ⓓ3
│    💭 yoker-cloud    — yoker-as-a-service, spin up instances      Ⓓ3 Ⓓ5
│    💭 yoker-ios      — manage instances from iPhone               Ⓓ3 Ⓓ5
├─ EXTERNAL PEERS
│    roomz (../roomz) — chat-room system bridged by yoker-chat
│    clevis · pkgq — key upstream packages
└─ SUPPORT
     yoker.dev (website, PyPI yoker-dev) · c4 (GENERIC agents/skills home)
     · c3 (inspiration; ~/.yoker/Makefile → c3/Makefile.yoker utility)
```

Legend: 🧰 exists, scope pending · 💭 idea only — boundaries undefined.

## 2. Project inventory (state at 2026-12-25)

| Folder | PyPI | Version | Git | Notes |
|---|---|---|---|---|
| yoker-core | yoker | 0.13.0 | master, clean | dev-deps not yet dependency-groups; `usage` not `help`; mutating `format-check`; hatchling ✓; TODO 60 items |
| yoker-chat | yoker-chat | 0.1.0 | feature/136-dependency-upgrade, paused | AGENTS.md missing; TODO 16 items — migration deferred (Ⓓ1/Ⓓ4) |
| yoker-assistant | yoker-assistant | 0.2.0 | master, clean | AGENTS.md ✓; TODO 5 items (non-checkbox, deferred backlog) |
| yoker-writing-assistant | yoker-writing-assistant | 0.1.5 | master, clean | AGENTS.md ✓; no TODO |
| yoker-memory | yoker-memory | 0.1.0 | master, clean | AGENTS.md missing; uv_build + py3.13 pin = standard deviations (initial setup, no real work yet); Makefile = bare include |
| yoker-test | yoker-test | 0.1.0 | master | TODO 39 items (structured, migration-ready); stray untracked scratch files pending owner-approved deletion |
| yoker.dev | yoker-dev | 0.1.0 | master, clean | website — standard applicability to be classified |
| — (GitHub only) | yoker | 0.13.0 | master = yoker-core master | **yoker repo held available for repurposing** as the top-level aggregating package + future program-level home (DEC-08.2) |

Backlog totals at migration start: core 60 · test 39 · chat 16 · assistant 5.

## 3. Open decision points

| # | Topic | Status |
|---|---|---|
| Ⓓ2 | Plugin contract: extras naming, versioning, who pins what | Partially resolved — versioning/pins by **DEC-11**; remaining: extras *naming* conventions |
| Ⓓ3 | Shared "managed yoker instance with observable output" concept — does its API belong in core SDK; scopes dashboard/macos/cloud/ios | After Ⓓ2 |
| Ⓓ5 | yoker-cloud: touches existing k8s/cloudflare infra | After Ⓓ3 |
| 👤 | Entry-point name for extracted interactive/batch apps — `yoker-cli` (owner lean) vs other | **Owner decision pending** — gates only the extraction wave (DEC-08.3/DEC-12-W3) |

## 3.1 Resolved decision points

| # | Topic | Resolution |
|---|---|---|
| Ⓓ1/Ⓓ6 | Distribution topology | **DEC-08/09/10/11**: dual-repo topology, staged migration, shared `yoker.*` namespace, lock-step 0.14.0 start with `~=X.Y.0` core pin and floor-only satellites. |

## 4. Work order (DEC-12 — per-package waves)

- Per-package waves; instruction hygiene rides each project's own wave.
  TODO→issues migration is **JIT** (DEC-03): a project's backlog migrates
  only when that project enters scope for new feature work — migrate,
  then proceed. Stage 0 foundations done. Program tooling (c4) built
  alongside as waves demand it (timing: owner).

- **W1 — core+yoker switch, release 0.14.0 (both dists)**: yoker-core
  dist debut **with all pending new features** (full feature release,
  DEC-08); then the aggregator migration (DEC-08.2), also 0.14.0.
  No bulk TODO migration in W1 — JIT applies from W2 onward.
- **W2 — demo packages**: yoker-assistant · yoker-writing-assistant
  (published; reference/demo role, not satellites): standard conformance,
  AGENTS.md, JIT TODO→issues, namespace decision (DEC-10)
- **W3 — first real satellite: yoker-cli extraction** → yoker 0.14.1;
  script handover per DEC-09; naming decision gates this wave only
- **W4 — yoker-test** (not yet published — clean slate) **+ yoker-memory**
  (against a released core; pipeline-hooks dependency floor)
- **W5 — integrations & ideas**: yoker-chat fate (bridge vs deprecate) ·
  yoker-dashboard · yoker-macos-app · yoker-ios-app scoping (Ⓓ3 gate) ·
  docs topology landing (DEC-19: per-project RTD sites + small program
  front door on the umbrella — **flagged check: the RTD project's git
  binding currently still points at the monolith-era repo and silently
  tracks `christophevg/yoker` after the cutover until moved**)

## 5. Reference records elsewhere

- `yoker-core/analysis/yoker-split-analysis.md` — the full package-split
  design with **owner decisions D1–D30** (do not re-derive; extend it)
- yoker-test TODO P3.1–P3.6 — split prerequisites (CommandSpec, manifest,
  router, ConfigIsMissing)
- `yoker-core/analysis/pipeline-hooks.md` + `analysis/yoker-memory-plan.md` —
  locked yoker-memory design (do not re-litigate)
