# ECOSYSTEM.md — Yoker Program Overview

> Program-level living document, held at the umbrella — this very repo
> (`christophevg/yoker`, the repurposed 0.13.0-era monolith repo) is the
> program level's home together with the aggregator/dispatcher package
> (DEC-01, DEC-08.2, DEC-22). Updated whenever the map, inventory, or
> decision points change.

## 1. The map

```
┌─ PROGRAM LEVEL ─ christophevg/yoker — ~/Workspace/agentic/yoker
│    THIS repo: top-level `yoker` package (dispatcher, DEC-22)
│    program-management agent + skills (built in ../c4)
│    consolidates: status, GitHub issues, STANDARDS conformance, CI health
│    records: STANDARDS.md (master) · ECOSYSTEM.md · DECISIONS.md · SESSION.md
├─ CORE ─ yoker-core  (github.com/christophevg/yoker-core; PyPI dist yoker-core)
│    pure SDK since 0.15.0 (router/app layer stripped to yoker-cli, DEC-22)
├─ SATELLITES (separate repos; register `yoker.commands` entry points)
│    🧰 yoker-cli (0.1.0, on PyPI) — chat/run/loop; provides `yoker cli …`
│       + standalone `yoker-cli` script
│    yoker-test (0.1.0, eval framework — split testbed per D23)
│    yoker-memory (0.1.0, scaffold conformed; build per plan — next major item)
├─ DEMOS (published, reference role — NOT satellites)
│    yoker-assistant (0.2.0) · yoker-writing-assistant (0.1.5)
│    yoker-examples (0.1.0) — didactic examples, read-and-run (DEC-23)
│    yoker-plugin-demo — workspace demo plugin (rides yoker-examples)
├─ APPS & INTEGRATIONS
│    🧰 yoker-chat (0.1.0) — today: roomz bridge, paused on
│       feature/136-dependency-upgrade; scope will move to yoker-bridge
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

## 2. Project inventory (state at 2026-12-28)

| Folder | PyPI dist | Version | Git | Notes |
|---|---|---|---|---|
| (umbrella) | yoker | 0.15.0 | master, ahead of origin | dispatcher + program records; extras: cli/docs/magic |
| yoker-core | yoker-core | 0.15.0 | master, ahead of origin | pure SDK since 0.15.0; `litellm` optional extra; TODO 60→issues pending (JIT, DEC-03) |
| yoker-cli | yoker-cli | 0.1.0 | master, ahead of origin | W3 extraction done (DEC-22); `yoker cli chat/run/loop` + `init`; flat `yoker_cli` import |
| yoker-chat | yoker-chat | 0.1.0 | feature/136-dependency-upgrade, paused | AGENTS.md missing; TODO 16 items — migration deferred (Ⓓ1/Ⓓ4) |
| yoker-assistant | yoker-assistant | 0.2.0 | master, clean | AGENTS.md ✓; TODO → issues migrated (live as #12–16) |
| yoker-writing-assistant | yoker-writing-assistant | 0.1.5 | master, clean | AGENTS.md ✓; no TODO |
| yoker-memory | yoker-memory | 0.1.0 | master, ahead of origin by 1 | hatchling + py≥3.11 ✓ (de6eb2d, unpushed); standard Makefile targets + AGENTS.md still missing; plan doc committed in-tree; build targets PyPI yoker-core (no source refs, owner satellite policy 2026-12-28) |
| yoker-test | yoker-test | 0.1.0 | master | TODO 39 items (structured, migration-ready); stray untracked scratch files pending owner-approved deletion |
| yoker-examples | yoker-examples | 0.1.0 | master | didactic examples, read-and-run (DEC-23); no package install |
| yoker.dev | yoker-dev | 0.1.0 | master, clean | website — standard applicability to be classified |

Backlog totals at migration start: core 60 · test 39 · chat 16 · assistant 5.

## 3. Open decision points

| # | Topic | Status |
|---|---|---|
| Ⓓ2 | Plugin contract: extras naming, versioning, who pins what | Partially resolved — versioning/pins by **DEC-11**; remaining: extras *naming* conventions |
| Ⓓ3 | Shared "managed yoker instance with observable output" concept — does its API belong in core SDK; scopes dashboard/macos/cloud/ios | After Ⓓ2 |
| Ⓓ5 | yoker-cloud: touches existing k8s/cloudflare infra | After Ⓓ3 |

## 3.1 Resolved decision points

| # | Topic | Resolution |
|---|---|---|
| Ⓓ1/Ⓓ6 | Distribution topology | **DEC-08/09/10/11**: dual-repo topology, staged migration, shared `yoker.*` namespace, lock-step 0.14.0 start with `~=X.Y.0` core pin and floor-only satellites. |
| 👤 | Entry-point name for extracted interactive/batch apps | **Resolved: `yoker-cli`** — the W3 satellite shipped as `yoker-cli` 0.1.0 (on PyPI 2026-12-27). |

## 4. Work order (DEC-12 — per-package waves)

- Per-package waves; instruction hygiene rides each project's own wave.
  TODO→issues migration is **JIT** (DEC-03): a project's backlog migrates
  only when that project enters scope for new feature work — migrate,
  then proceed. Stage 0 foundations done. Program tooling (c4) built
  alongside as waves demand it (timing: owner).

- **W1 — core+yoker switch, release 0.14.0 (both dists)**: ✓ done
  (both dists on PyPI 2026-12-25).
- **W2 — demo packages**: ✓ done (yoker-assistant · yoker-writing-assistant
  conformed, DEC-20 namespace ruling executed).
- **W3 — first real satellite: yoker-cli extraction**: ✓ done — released
  as 0.15.0 lock-step (renumbered from DEC-21's planned 0.14.2, DEC-22):
  umbrella dispatcher + `yoker[cli]` extra + core app-layer strip.
- **W4 — yoker-test** (not yet published — clean slate) **+ yoker-memory**
  (build against PyPI-published yoker-core; pipeline hooks live in
  0.14.0+; plan revised 2026-12-28 per satellite policy — no source-tree
  deps) — next. yoker-memory is first in line; plan is current, scaffold
  committed (+1 unpushed), build order §11 steps 2–10 open.
- **W5 — integrations & ideas**: yoker-chat fate (bridge vs deprecate) ·
  yoker-dashboard · yoker-macos-app · yoker-ios-app scoping (Ⓓ3 gate) ·
  docs topology landing (DEC-19: per-project RTD sites + small program
  front door on the umbrella — **flagged check: the RTD project's git
  binding currently still points at the monolith-era repo and silently
  tracks `christophevg/yoker` after the cutover until moved**). The
  umbrella's docs/ site itself is live (committed, pushed pending — rides
  the parked-push stack).

## 5. Reference records elsewhere

- `yoker-core/analysis/yoker-split-analysis.md` — the full package-split
  design with **owner decisions D1–D30** (do not re-derive; extend it)
- yoker-test TODO P3.1–P3.6 — split prerequisites (CommandSpec, manifest,
  router, ConfigIsMissing)
- `yoker-core/analysis/pipeline-hooks.md` + `yoker-memory/analysis/yoker-memory-plan.md` —
  locked yoker-memory design (do not re-litigate; header revised 2026-12-28
  for the PyPI-published-core satellite policy)
