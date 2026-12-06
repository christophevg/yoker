# TODO

## Backlog

### Code Quality

- [ ] **Plugin config bootstrap: string annotations crash the CLI path + plugin fields leak into CLI**
  - **Problem 1 (clevis):** clevis `_configure_fields()` passes the raw dataclass annotation object to argparse as `type=`. When the plugin config class module uses `from __future__ import annotations` (PEP 563), annotations become strings (`'str'`), and argparse raises `ValueError: 'str' is not callable` at parser configuration — the failure surfaces as `Error: 'str' is not callable` when starting `yoker chat` with a `config_class` plugin. Reproduced 2026-09-13 (carter repo, `tests/test_scratch_bootstrap_repro.py`): probe → augment → `cli=False` load all pass; the crash only happens with `cli=True` (real chat load). Workaround: never use PEP 563 in a plugin's tool-config module.
  - **Problem 2 (yoker, related):** the bootstrap appends one field per plugin to `ToolsConfig` via `augmented_config_class()`. These fields are CLI-visible, so every plugin config knob becomes a CLI flag (`--tools-vault-writer` etc.) and pulls the plugin's annotations into clevis's parser walk. Intended: plugin config is TOML-only.
  - **Fix (yoker):** append the plugin fields with `metadata={"cli": False}` in `plugin_bootstrap.py::_augmented_tools_config()` so they stay loadable via TOML (`[tools.<plugin>…]`) but are excluded from CLI argument generation (clevis `register_field` supports exactly this). Plus a regression test: augmented `ChatConfig` load with `cli=True` + a `config_class` plugin.
  - **Fix (clevis, deeper):** resolve string annotations via `typing.get_type_hints` before argparse registration so PEP 563 dataclasses work generally (touches type-walking internals — `unpack_type`/`_iter_cli_fields` — needs its own tests; higher blast radius).
  - **Priority:** Medium — blocks any plugin whose config module uses PEP 563; the yoker-side fix is small
  - **Severity:** Medium — startup crash (hard failure), workaround exists

### Tooling notes (from 0.11.0 release session)

- [ ] **PathGuardrail refactor — eliminate duplicated validation blocks between Read/Write**
  - `src/yoker/tools/guardrails/path.py`: `WritePathGuardrail.validate()` fully overrides `ReadPathGuardrail.validate()` (no `super()` call), producing large parallel blocks — empty-path check, null-byte check (added in 0.11.0), length/format checks etc. duplicated in both classes. Next safety check added to only one variant silently leaves the other unprotected (root cause of the Windows null-byte hole fixed in 0.11.0).
  - **Fix:** Factor shared validation into the base class (common checks: empty, null-byte, structure) with polymorphic plugin-URL policy ("allowed if configured" for read / "never for write"). Regression proof to preserve: platform-agnostic null-byte tests incl. `test_write_rejects_null_byte`, plus 4-case parametrized security test.
  - **Priority:** Medium
  - **Severity:** Medium — architecture-level duplication makes future divergent-guardrail bugs likely

- [ ] **Makefile: generalize `test-py310` into parameterized `test-py VERSION=...`** — single target forwarding to `uv run tox -e py$(VERSION)`; add same for a per-leg `check` variant if useful.
- [ ] **conftest.py plugin fallback is silent** — `tests/conftest.py` installs the demo plugin via subprocess with `check=False` and swallowed output (pytest-configure time); failures surface later as confusing `ModuleNotFoundError`/`PluginError` in tests. Make the fallback loud (fail with clear message) or remove it now that the plugin is a proper dev dependency.
- [ ] **`session`/`sleep` shadowing smell** — public API functions re-exported from `__init__.py` shadow same-named submodules (`yoker.session`, `yoker.builtin.sleep`); caused 3.10 mock-target failures (`patch("yoker.session.Agent")` resolves to the function). Product rename is a breaking change — evaluate for a future major version; meanwhile tests must patch via explicit module refs (done in 0.11.0).
- [ ] **`demos/agent-tool.md`: review script** — currently produces too much output, and the generated `media/demo-agent-tool.svg` had to be reverted after regen (small rendering bug; not fixed in 0.12.0). Owner: review script output volume + bug later.
- [ ] **Major docs/ content update** — the docs build is verified clean, but docs/ CONTENT has not been systematically updated against recent releases (no docs/ content commits in recent git history). Schedule a full content refresh, ideally alongside the analysis/ corpus consolidation so both reflect the same current-state picture (covers the pipeline-hooks feature and `make check`/`make test-all` targets too).

### Agent Behavior & Instructions

- [ ] **Agent lifecycle management — per-type limits, idle-timeout auto-release, capacity surfacing** — agents spawn until the session limit is reached, then fall back to `send_message`; a needed type may have no active agent to message. Still open (parts 1/2-core/4 done: `ephemeral` spawn flag, best-practice guidance, `release_agent` tool — `5a8932a`, shipped 0.11.0 + 0.12.0):
  - **Per-type agent limit** — configurable per-type limit on concurrently active agents, so the global limit isn't exhausted by one type while a different type is needed.
  - **Idle-timeout auto-release** — release keep-alive agents after a configurable idle timeout (no messages for N turns).
  - **Capacity/type surfacing** — surface active agent count + remaining capacity (and which types are active, with IDs) in the `agent` tool result and/or `send_message` errors, so the LLM can choose re-use over spawning.
  - **Priority:** High
  - **Severity:** High — agents can hit the limit before spawning the right types, breaking multi-agent workflows.

### Documentation & Analysis

- [ ] **First full run: consolidate legacy `analysis/` corpus into `analysis/functional.md`** — the analysis/ folder holds ~90 legacy analysis documents; per-release consolidation (release process R1) only merges documents newer than the last consolidation, so this one-time bulk run is needed first. After the run, per-release consolidation stays lightweight forever. If gaps are found, the deleted `research/` corpus remains recoverable from git history (pre-cleanup commit).
  - **Priority:** Medium — blocks nothing, but the per-release step assumes it
  - **Note:** new `research/` documents are consolidated at each release and deleted after consolidation (release process R1); this backlog item covers only the one-time legacy backlog.

### Tool Enhancements

- [ ] **Agent feedback T1: `verify="compiles"` parameter on `write`/`update`**
  - Source: feedback.md (2026-09-12 agent friction report), item T1 — highest field value of all items. The diff channel (#62) shows *what changed* but never verifies the result *parses*: agents kept shipping Python with a syntax error, seeing "File written successfully", and burning turns on the next import/pytest failure.
  - **Design (owner-approved 2026-09-16):** optional `verify` parameter on `write`/`update`; for `.py` targets, `verify="compiles"` runs an in-memory `ast.parse` on the resulting content — no subprocess, works in the tool sandbox. On failure the tool returns an error with the parse exception and line/column, and does NOT write (update) / returns the write failure.
  - **Decision:** NOT enabled by default (owner: "not by default, we can review later, if agents always turn it on"). Ship the opt-in parameter, observe usage, revisit default after field experience.
  - **Priority:** Medium — highest-value item from the friction report; small, self-contained
- [ ] **Verify "twice duplicated lines" `update` hazard vs. anchor-duplication guard (`beed089`)**
  - Forensics on all archived session logs (Sep 9 hq: 27 `update` calls; Sep 11 hq: 87 calls/91 results; reporting session: 13): zero actual line duplication, every diff honest, 10 duplicate-anchor attempts correctly rejected. The hazard phrase was authored in an unarchived session (between Sep 9 ~17:44 and Sep 11 13:51) and then only ever *read*, never rewritten with new evidence.
  - **Task:** date the guard commit against the hazard window (`git log -S allow_duplicate_anchor`); add pinning regression tests for the anchor-insert + string-replace paths; then **correct** hq/SESSION.md's harness note ("fixed by the anchor-duplication guard; keep re-read-after-structured-edit as generic hygiene") instead of restoring the stale claim.
  - **Priority:** Low
- [ ] **#56: `github` tool: `workflow_view` output too large** — 20KB overflow; compact default + opt-in `fields`, mirroring the `pr_list`/`issue_list` pattern. **Priority:** Medium

- [ ] **#57: `git` tool: read-only ops on protected paths trigger write-approval prompts**
  - Owner ruling: as-designed; needs a design decision (label subcommands read/write internally). Kept in backlog — **Priority:** Medium — explicitly "not enough incidents yet, design-later".

- [ ] **#67: bootstrap wizard intercepts `--help`/`--version`** — **Priority:** Low (owner: very low, needs more incidents)

- [ ] **#69: `git` tool: missing `stash` + branch deletion** — **Priority:** Low (owner: needs more incidents; permission-model design needed when picked up). Overlaps with the `git restore` / `git stash` line below.
- [ ] **Agent feedback T3: `git init` operation — REJECTED (owner decision 2026-09-16)**
  - Feedback.md item T3 proposed adding `init` to the git tool's allowed/auto-approved commands. Owner ruling: `git init` is so fundamental to the overall workflow that it stays a manual, owner-performed action. Recorded here so the proposal is not re-raised; remove only with a new owner decision.

- [ ] **`search` tool: `include_pattern` for directories** — cannot search within a specific subdirectory pattern
- [ ] **`read` tool: binary file detection** — reading a binary file returns garbled content. Should detect and warn/skip like `search` does
- [ ] **`git` tool: `git merge` operation** — complete the branch workflow (create → work → commit → switch → merge)
- [ ] **`git` tool: `git restore` / `git stash`** — `checkout` is done, but `restore` (discard changes) and `stash` (temporarily shelve work) are still missing
- [ ] **`write` tool: per-call `overwrite` flag** — **Decision: under investigation (2026-09-02).** Owner is testing with `allow_overwrite = true` (config) to evaluate the blast radius; will then decide between keeping config-only, per-call argument, or both. Previous "not implementing" ruling reverted. Note: `protected_files` guardrail remains the safety net in all variants.
- [ ] **`make` tool: arbitrary target args** — some Makefile targets need arguments that aren't env vars (e.g. `make clean V=1`). Consider `make_args` parameter with sanitization
- [ ] **`file` tool: `stat`/`info` sub-operation** — return file size, type, modification time without reading content
- [ ] **`file` tool: `diff` sub-operation** — compare two files without reading both into context

### UX Polish
  - Idea (2026-09-03, dogfooding session): compact progress tag on tool-call lines, e.g. `● 14:32:07 [#T2/R3/4/7] read(...)` — dim/styled to match `TOOL_STYLE`; optionally on result lines too.
  - Domain model (verified in code): a turn = 1..N server requests (`process_message` `while True` loop, `core/_processing.py:301`); each request may carry a batch of tool calls (`_execute_tool_calls`, `_processing.py:953`). Batch size known only at execution time (after dedup); no turn-wide total is knowable — the model decides turn-by-turn whether to continue. Honest counters only: per-batch `{x}/{N}`, running turn count `#k`, request index.
  - Counter sources: **#Turn** — bridge already forwards `TURN_START` (`bridge.py:108`), UI-side counting is free; **#Request** — must bubble from the core loop (no event fires between the last `TOOL_RESULT` of one batch and the first `TOOL_CALL` of the next, so the UI cannot infer request boundaries); **#ToolCall** — same core bubbling ride.
  - Implementation shape: append defaulted fields (`request_index`, `tool_index`, `tool_total`, `turn_tool_count`) to `ToolCallEvent`/`ToolResultEvent` (`events/types.py:146`); thread an iteration/running-count state object through `process_message` → `_execute_tool_calls` → `_execute_single_tool_call` (per-turn state pattern already exists: `_EscalationState`, `turn_start`, `_processing.py:290-299`); bridge passes fields through (`bridge.py:126-137`); new optional kwargs on `output_tool_call`/`output_tool_result` in the handler protocol + interactive/batch implementations. Persistence unaffected — generic `asdict` round-trip in `events/recorder.py` rides along. Estimate: ~6 files, mostly mechanical.
  - Constraint: counters maintained **per agent tag** — multi-agent sessions interleave sub-agent events in one stream; a global counter would jump meaninglessly. Bridge already passes `agent` to the UI methods.
  - Open design decision: `#ToolCall` flavor — A: running count within turn (`[#T2/R3/C14]`), B: batch position with total (`[#T2/R3/4/7]`, answers "how many still coming" per batch), or both. Lean: B first, `#k` as possible follow-up.
  - Related insight: every batch triggers a feedback request carrying the entire context — larger batches mean fewer round trips (execution within a batch is sequential, `_processing.py:980`).
  - **Priority:** Medium

- [ ] **Pause feature — Ctrl+C pauses at a stable point mid-turn, Ctrl+D exits**
  - Idea (2026-09-03, dogfooding session): a signal while everything is running that lets the turn finish to a stable point and then pauses — the user can interfere when a long-running process goes in the wrong direction, instead of waiting for the end of the turn.
  - Stable point (verified in code): end of the current tool batch in `process_message`'s `while True` loop (`core/_processing.py:301`) — all tool results recorded, tool-call/result pairing intact — before the next server request. Pause flag checked there; break cleanly, return partial content, agent stays alive, REPL returns to the prompt. The next user prompt IS the steering correction (full context; no resume machinery needed).
  - Context marking: inject a system note on pause ("[paused by user after this tool batch]") — precedent exists: `_maybe_inject_escalation` injects a system message at the same spot (`core/_processing.py:986`).
  - Interaction design (owner-confirmed): **Ctrl+C = pause** (single tap, any time); **Ctrl+D = exit** (at prompt — already existing behavior, `chat.py` `get_input()` returns None on EOF and the REPL breaks). No double-tap convention needed. At the input prompt Ctrl+C shows a hint ("No turn running — Ctrl+D exits") instead of exiting.
  - Implementation shape: core pause flag mirrors the idle-watchdog cancellation path (`core/__init__.py:388-427`, `_timed_out` + `_process_task.cancel()`) but returns normally instead of raising to the caller; SIGINT handler via `loop.add_signal_handler` sets the pause flag (Ctrl+C never kills anything — eliminates the double-tap problem at the root); `PauseEvent` (additive event, generic `asdict` serialization in `events/recorder.py` rides along) + UI indicator; REPL error handling mostly unchanged. Estimate: core ~50 lines + event/UI plumbing.
  - Windows caveat: `add_signal_handler` is unsupported for SIGINT on the Proactor loop — fallback: catch CancelledError from `process()` and convert to pause (Windows is a secondary target).
  - Open design question: multi-agent scope — v1 pauses the current agent only; team-wide pause (should sub-agents keep running?) is an open item.
  - **Priority:** Medium
- [ ] **Config file permission errors produce raw stacktrace — add graceful error handling**
  - When `yoker.toml` has incorrect file permissions (not `0600`), Yoker crashes with a raw Python stacktrace instead of a clean, user-friendly error message
  - **Fix:** Catch the permission/security error during config loading and present a clean message: "Your config file at {path} has insecure permissions (expected 600). Run: chmod 600 {path}"
  - **Priority:** Medium

- [ ] **Git commit approval dialog shows raw data — format clean commit overview**
  - When the git commit operation requires interactive approval, the approval dialog shows raw internal commit data rather than a clean, human-readable summary of what files will change and what the commit message will be
  - **Fix:** Enhance the commit approval preview to show: staged files (list), commit message (formatted), and a clear Y/N prompt
  - **Priority:** Low

- [ ] **`yoker chat` initial prompt option** — accept an option to provide an initial prompt to start the chat with
- [ ] **Interactive UI handler Panel output** — the interactive UI handler outputs responses in a Panel. Fine for chat but not for the bootstrap wizard.

### Context Management & Usage

- [ ] **Context Management — TTR, Forget Tool, /compact, Context Budget**
  - TTR (time-to-remember): per context item type, configurable turns before items are dropped
  - Forget tool: allow LLM to explicitly choose to forget a context item
  - /compact command: manual context compaction
  - Context budget visibility: add remaining context budget to `/context` command
  - May use usage stats as a trigger to automatically manage context

- [ ] **Usage Stats — Ollama usage API improvements**
  - Continue improving Ollama usage API integration
  - Add to stats: total session/weekly cost, turn cost, cost per tokens
  - Track context size as a statistic alongside usage

### C3 Migration

- [ ] **C3 toolset evaluation**
  - Audit C3 agent/skill definitions against yoker toolset
  - Check if instructions are possible with current yoker tools
  - Result: report stating which tools/options are missing and how instructions can be rewritten
  - **Output:** `analysis/c3-toolset-evaluation.md`

- [ ] **C3 agents/skills porting**
  - Port C3 agents and skills to work with Yoker (or make C3 dual-compatible)
  - Include instructions to "ask for tools/more options" if yoker toolset limits the LLM
  - Open question: where to host yoker-specific vs claude-specific definitions
  - **Depends on:** C3 toolset evaluation

### Network Resilience

- [ ] **Network error retry** — on network error, retry with configurable time interval for a configurable number of attempts

### MBI-008: Prompt Sets (full)

All 13 injection points, 2 prompt sets (Yoker default + Claude Code demo), Jinja2 templates, plugin integration. Only IP-12 (context overflow management) was pulled into pre-release.

**Analysis:** `analysis/mbi-prompt-sets.md`

### MBI-009: Toolset Coverage (rest)

Remaining tools and enhancements not pulled into pre-release:
- `pytest` tool (Tier 2)
- `file` tool — chmod, symlink sub-operations (Tier 2)
- `askuserquestion` tool — static built-in, interactive (Tier 2)
- `lint` tool — consolidated ruff + mypy (Tier 2)
- `uv` tool — package management (Tier 2)
- `git` enhancement — add + checkout (Tier 3)
- `webfetch` enhancement — prompt parameter (Tier 3)
- `read` `package://` URL support (deferred from pre-release slice)
- `multi-write` tool — batch creation of multiple files in one tool call (optimization, post-release)

**Analysis:** `analysis/mbi-toolset-coverage.md`

### Maintenance

- [ ] **M.1 Rename `yoker:` plugin tools to `builtin:`** — rename namespace; hide `builtin:` prefix in `/tools` listing; update docs
- [ ] **M.3 Namespace from Plugin/Package** — allow namespace configuration derived from plugin/package, not from skill/agent frontmatter; update SkillLoader and AgentLoader
- [ ] **M.5 Bare-Name Resolution at Registry Level** — agent/skill definitions should register bare tool names as-is (no namespace prefixing at load time). Resolution should happen at the ToolRegistry/SkillRegistry level when the name is used (e.g. during `_filter_tools_by_definition`): look up the bare name across all namespaces; if exactly one match exists, use it; if multiple, raise an ambiguity error listing the full namespaced candidates. This eliminates the `_YOKER_BUILTIN_TOOLS` duplication hack (added as a hotfix for the release-manager tool loss bug) and the `_namespace_tools` function's builtin-detection branch. The registry becomes the single source of truth for what tools exist and how bare names resolve. **Depends on:** M.3 (namespace from plugin/package, not folder name — e.g. C3 agents/skills should get `c3:` not `agents:`/`skills:`)
- [ ] **M.4 Clean Up Duplicate Tests** — review all tests for duplicates; consolidate; maintain coverage
- [ ] **M.6 Loader Consolidation — single shared config-loading entry path** — four entry points currently exist (`get_yoker_config`, `get_yoker_config_with_manifest`, `load_subcommand_config`, `load_subcommand_config_with_manifest` in `cli/shared.py`), spanning three invocation styles; `load_subcommand_config_with_manifest` reimplements the Clevis cascade by hand (TOML loads, section extraction, deep-merge, CLI, `from_dict`) although `build_default_cascade` + cascade layers can express the same; `get_security_config` dev/test bypass is duplicated verbatim in `config/__init__.py` and `cli/shared.py`. Consolidate into one internal `load_config(config_class, *, section=..., manifest=..., cli=...)` primitive in `yoker/config/loader.py`; needs a small Clevis addition (`get_config(..., section="run")` style parameter) or per-layer extraction in cascade lambdas. Requires every public loader to delegate — so future loaders cannot skip common behaviour (config bootstrap augmentation, security policy). Add a canary test: demo-plugin `config_class` + TOML table must yield a typed `config.tools.<plugin>.<field>` through EVERY public loader. Owner decision 2026-09-13: explicitly NOT now, backlog-only.

- [ ] **M.7 Defaults audit + owner configuration cleanup**
  - Review all personal `yoker.toml` files; identify which settings are constantly changed vs. the shipped defaults; evaluate which of those overrides should become the new defaults; then clean up all `yoker.toml` files so they contain only genuine deviations — tight, minimal configs.
  - Mixed topic: (1) improve yoker defaults where evidence supports it, (2) tighten owner configs accordingly (verify every removal before deleting; keep a per-file diff).
  - Related design question: extending configured lists (`allowed_operations`, `blocked_write_paths`, `filesystem_paths`, trusted plugins, ...) currently requires looking up the default, copying it and appending — no "extend the default" merge semantics. Evaluate list merge/extension semantics (e.g. an `extend` sub-key, default-merge with explicit-reset opt-out) as part of the defaults review.
  - **Priority:** Medium

- [ ] **M.8 Image-ref calibration poisoning — residual only (main work done 2026-10-03)**
  Mechanism (owner-confirmed 2026-09-22) and full original trace: git history of this file, pre-2026-12-06 cleanup. Implemented: the calibration gate skips `_capture_calibration` when the submitted view carried images (`_submission_image_count()` + `_context_submission_image_count` in `core/_processing.py`; `TestCaptureImageGate` in `tests/test_context_overflow_detection.py`) and image-bearing `llm_call` usage records carry `detail={"images": n}` — the phantom compaction trigger is structurally impossible. Also fixed: batch-read image guidance in `builtin/read.py` + `context/basic.py` (2026-10-03).
  **Open residue:**
  - Item 4: synthetic per-image token weight so the gauge is truthful *during* image-bearing turns (post-gate the direction of error is under-count — the safe one; cosmetics).
  - Decision preserved: NOT surfacing the image strip via the compaction UI panel (owner-rejected: a byte-deterministic projection getter must not gain event/dedup machinery).
  - Parked: sequential-read strip cliff (option A: strip boundary = last assistant msg with non-empty content) — batch reads work correctly; only the sequential variant strips the previous image early.
  - **Priority:** Low — residual is cosmetic/safe-direction; the acute failure class is fixed.

- [ ] **M.9 Unit-based age semantics for stub gates (`min_age_rounds`) (deferred 2026-11-03)**
  - Migrate the stub-stage age gates from completed turns to compaction rounds (`min_age_turns` → `min_age_rounds`; one round = an assistant tool_calls frame + its results — the existing `_atomic_units()`). Rationale discussed with owner 2026-11-03: turns vary wildly in length (1..30+ rounds), so a turn is a poor recency ruler; unit-based age is smooth instead of flipping whole turns from protected to stubbable at the completion cliff (a long in-flight turn is age 0 as a block, then age 1 ALL AT ONCE when the final prose lands).
  - **Counterintuitive trade to keep in mind:** unit-gating stubs MORE within a turn, not less — turn-gate 1 spares every round of the in-flight turn; a unit-gate of 2 spares only the last 2 rounds. Default must be tuned from real telemetry (persisted compaction run reports — how often/deep cutoff goes), NOT hand-guessed.
  - **Done first (2026-11-03, prerequisite):** `force_stub_tool_results` got the turn-based fence (`min_age_turns`, default 1 — never stub the in-flight turn's results), fixing the mid-turn fresh-skill-output destruction. The unit migration retunes BOTH stub stages; ship after 0.13.0 with telemetry in hand.
  - **Priority:** Low-Medium — refinement; the turn-fence already removes the acute failure class
### S.1: Secure API Key Storage with Keyring

- [ ] **S.1 Secure API Key Storage with Keyring** — use Python `keyring` library; during bootstrap wizard store via keyring; fallback to config file if unavailable; support all providers

### Plugin Config Registration (follow-ups)

Design settled + implemented 2026-09-13 (`7.1` design, `7.2` feature branch `feature/plugin-config-bootstrap`): plugins declare a typed `ToolConfig` hierarchy via `PluginManifest.config_class`; a bootstrap probe imports manifests and augments `ToolsConfig` (one field per plugin), so TOML reaches plugin tools as `config.tools.<plugin>.<tool>`. No Clevis changes. Details: git history of this file, pre-2026-12-06 cleanup; demo plugin ships the documented implementation.

- [ ] **7.2-followup Source-plugin tool config not bootstrap-augmented** — `yoker run` source plugins (agent.toml-declared sources) load after the trust gate, so their tool config is not bootstrap-augmented and comes with defaults. Extending the augmentation to source plugins requires reading their manifests before/during the config load without weakening the trust-gate ordering invariant.
- [ ] **7.3 Consolidate WebGuardrailConfig Classes** — remove duplication; create unified class.

### Other Deferred Items

- [ ] **3.4 Configurable Components Infrastructure** — base classes (SetMetadata, ComponentSet, ComponentLoader); resolution strategy; directory structure. See `analysis/configurable-components-design.md`
- [ ] **3.6 Skills Sets Implementation** — create skills/sets/default/ and skills/sets/minimal/; implement SkillLoader with set support. **Depends on:** 3.4
- [ ] **3.7 Agent Sets Implementation** — create agents/sets/default/; implement AgentLoader with set support. **Depends on:** 3.4
- [ ] **3.9 Lazy Loading Implementation** — LazyToolRegistry, LazySkillLoader, core tools set. **Depends on:** 3.4, 3.5, 3.6, 3.7
- [ ] **2.13.1 Local WebSearch Backend** — LocalWebSearchBackend using DDGS library (offline-first)
- [ ] **2.13.2 Local WebFetch Backend** — LocalWebFetchBackend using httpx + Trafilatura (full control)
- [ ] **R.1 Hermes Agent Comparison** — research Hermes architecture; compare to Yoker; document findings
- [ ] **MBI-007 7.8.7 ListAgents tool** — session-injected tool returning (name, status) for active agents
- [ ] **MBI-003 3.7 Auto-generate functions for detected skills/agents** — deferred per design doc section 10
- [ ] **Evaluate basic instructions** — review examples like https://github.com/multica-ai/andrej-karpathy-skills/blob/main/CLAUDE.md
- [ ] **`yoker init` config generation option** — option to generate config that only includes default overriding values
- [ ] **yoker-memory** — long-term memory for yoker agents: background extraction of durable user facts from every prompt, stored memory addendum appended to each user message (approval-gated until trusted via `[plugins.hooks] auto_approve`), `recall` tool. **Fully designed 2026-12-06 — build docs:** `analysis/pipeline-hooks.md` (yoker-side generic plugin pipeline hooks, the 0.14.0 feature, implement FIRST) + `analysis/yoker-memory-plan.md` (the package, built against the unreleased yoker via editable path dep). All design decisions owner-ruled and locked — do not re-litigate, see the docs' decision tables. **(2026-12-06: seam PH.1–PH.7 COMPLETE — commits 2101c9b…7f2c92f on master; this entry is now the umbrella for the `../yoker-memory` package build itself, the next major work item.)**
- [ ] **yoker-dashboard** — a web interface on top of a running yoker instance offering a visual, point and click interface to the running agentic team. Inspiration: https://github.com/Bennettxai/FounderOS-DEMO
- [ ] **Unknown config key detection — warn on removed/renamed settings**
  Clevis (via dacite) silently ignores TOML keys that don't map to dataclass fields. After the path guardrail redesign, old keys like `allowed_extensions`, `blocked_patterns`, `blocked_extensions`, and `protected_files` are silently dropped — the user gets no feedback that their config is stale. Investigate options: (a) post-load validation in Yoker that checks the raw TOML dict for known-removed keys and warns with migration guidance, or (b) upstream support in Clevis for a strict mode that rejects unknown keys.
- [ ] **Subcommand-aware permission annotations (deferred — fundamental redesign)**
  - `git`'s `path` is annotated `WritePath` because some operations consuming it
    are destructive (checkout, rm, pull) — worst-case semantics by design. This
    makes read-only operations (`git diff` on a protected file) fire the
    protected-path approval prompt. The annotation system cannot express
    "depends on subcommand" today; fixing it properly requires a fundamental
    redesign of the permission annotation system to take subcommands into
    account. Deferred as too big for now.
  - Related note: `git checkout` with a branch named like a file pathspec
    (e.g. `args={"branch": "Makefile"}`) would attempt a file restore — an
    operation-level approval question, unchanged by this issue.
  - **Priority:** Low (as-designed trade-off, UX cost only)
  - **Severity:** Low — prompt is honest (see git approval-prompt provider),
    but noisy for read operations
