# TODO

## Backlog

### Pipeline Hooks — yoker-memory seam, 0.14.0 feature (PH.1–PH.7)

**How to work this section:** pick the **top-most unchecked item** as the next
session's task. Build doc: `analysis/pipeline-hooks.md` — **self-contained, all
design decisions owner-ruled and LOCKED (2026-12-06): do not re-litigate**; every
item below cites its spec §s. Working mode: each item is one session, ends with
`make check` green (timeout ≥ 300 s — big suite) and its own commit with the trailer
`🤖 Implemented together with Yoker`.
All anchors below verified against master on 2026-12-06; spec line numbers drift —
locate by quoted code. Test file (created in PH.1, extended by every item):
`tests/test_core/test_pipeline_hooks.py`; fake-backend/approval patterns:
`tests/test_core/test_tool_args_hook.py`. M.8 background: entry "M.8 Image-ref
calibration poisoning" in this file.

- [x] **PH.1 — `core/hooks.py` pure functions + plugin/config plumbing** — DONE 2026-12-06: commit d892294 (+44 tests; one accepted mechanical deviation: `plugins/__init__.py` re-exports `PipelineHook` LAZILY via PEP 562 `__getattr__` — an eager import crashes `import yoker` through the plugins←core←agents mid-init cycle; public surface unchanged, test-pinned)
  Spec: §3.1–§3.3, §4.1–§4.4. New `src/yoker/core/hooks.py` (~180 LOC):
  `PipelineHook` protocol (optional methods via `getattr`), `CONTRIBUTION_ROLES =
  {"user","system"}` (stored additionally requires role "user"; no `tool_calls` key),
  `collect_hook_contributions` (validates, tags `plugin=<source>`, per-hook
  fail-safe), `apply_contribution_gate` → **`(full list with outcomes
  allowed/skipped/dropped, approved subset)`**, `merge_stored_contributions`
  (raw message stays byte-exact prefix, join with `"\n\n"` in order),
  `emit_turn_end_hooks`. `plugins/manifest.py`: `hooks: list` factory field;
  `plugins/loader.py`: `PluginComponents.hooks` + collection + `hooks=len()` log;
  `plugins/__init__.py`: re-export `PipelineHook`. `config/__init__.py` (~L1223
  `PluginsConfig`): `HooksConfig(auto_approve: tuple[str,...] = ())` +
  `PluginsConfig.hooks` — injection-trust, separate from `[plugins.trusted]`
  load-trust. Tests: pure-function cases — validation drops (§6.8: role="tool",
  stored+role="system", non-list return; one bad item drops the whole hook's
  contribution), gate outcomes with fakes (§6.6 logic level:
  auto_approve→allowed/no handler call, handler True/False→allowed/skipped, no
  handler→dropped), merge prefix invariant (§6.3). Nothing wires into the Agent yet —
  additive only, suite stays green.
- [ ] **PH.2 — Agent ownership: factory collection, `(source, hook)` pairs, `aclose` drain**
  Spec: §4.5. `core/__init__.py` `Agent.__init__`, immediately after
  `loaded_plugins = list(load_plugins(self.config, self._cli_plugins))` (~L148):
  per-plugin factory call with `self.config`, `None`→opt-out, raising→log+skip,
  store **`(source, hook)` PAIRS** in `self._pipeline_hooks` (source = plugin
  package name — the gate needs it), init `self._turn_augmentation = None`, log
  `pipeline_hooks_loaded`. `Agent.aclose()` (~L751): `await hook.close()` per pair,
  exceptions logged never propagated. `session/` needs **zero changes**
  (`_create_agent` passes `plugins=`; `__aexit__` already awaits `aclose()`).
  Tests: §6.2 (factory once per agent with config, None opt-out, raising factory
  skipped w/ warning, count logged), §6.14 drain incl. raising `close()`, spawned
  agents get own instances. Hooks loaded but not yet fired — behavior unchanged.
- [ ] **PH.3 — The seam + `HookAppliedEvent` + M.8 estimate/calibration (highest risk)**
  Spec: §3.4, §4.6.1–§4.6.4, §4.7. Events first: `events/types.py` —
  `HOOK_APPLIED = auto()` + frozen `HookAppliedEvent(contributions: list[dict])`
  (carries the **FULL** list incl. skipped/dropped — audit contract; follows the
  `ContextOverflowEvent` frozen pattern); **`events/recorder.py` `EVENT_CLASS_MAP`
  entry (~L44) — easy to miss, deserialize round-trips fail without it.** Then
  `_processing.py`: in `process_message` between the `TurnStartEvent` emit (~L308)
  and `agent.context.start_turn(message)` (~L309): `collect_hook_contributions`
  → if any: `apply_contribution_gate` → `emit(HookAppliedEvent(full))` → set
  `agent._turn_augmentation = [ephemeral of approved]` →
  `message = merge_stored_contributions(message, stored of approved)` →
  `start_turn(merged)`. Clear `_turn_augmentation` in the `finally:` block
  (~L344 `agent._turn_phase = None` anchor). `_chat_stream` (~L1092):
  `messages = agent.context.get_context() + aug` (view END, new list).
  **M.8 (mandatory):** `_manage_context_overflow` estimate (~L596-598) AND
  `_capture_calibration` char4 (~L479) must both use `get_context() + aug` —
  else ephemeral tokens poison `_context_fixed_tokens` (the M.8 class).
  Deliberately WITHOUT aug (verified: stored-state/info sites): `remaining`
  (~L650), `_estimate_of` (~L1046), `_context_gauge` (~L1552). Stored addenda
  are automatically inside `get_context()` — zero special handling. Tests:
  §6.1 zero-overhead byte-identical + no event; §6.3 stored addendum (stored ==
  raw + `"\n\n"` + X, JSONL contains it, next-turn submission includes it);
  §6.4 ephemeral (submitted, never stored/persisted, cleared after turn);
  §6.5 both lifetimes one turn; §6.7 event iff any contribution, full list,
  all-skipped still fires, serialize/deserialize round-trip; §6.9 estimate
  includes ephemeral (overflow fires on context+aug, not context alone);
  §6.10 calibration purity (exact `input_tokens` → `_context_fixed_tokens ≈
  overhead`; **fails without the §4.6.4 fix — pins the invariant**); §6.13
  two plugins → declaration-order concatenation. UI display comes in PH.4
  (bridge ignores the event until then).
- [ ] **PH.4 — Turn-end dispatch + UI display**
  Spec: §4.6.5, §4.8. `_processing.py` `_process_message_loop`: on the
  `if not tool_calls:` normal-exit path, after the `await emit(_turn_end_event(...))`
  (~L392-394): `await emit_turn_end_hooks(agent, content)` — NOT on abort/timeout.
  `ui/bridge.py`: `output_hook_applied` dispatch after the
  `output_context_overflow` block (~L174-186), same `getattr` guard.
  `ui/handler.py`: document the optional protocol method (~L344 docstring-block
  pattern). `ui/interactive.py`: one dim line per event, e.g.
  `⟐ yoker_memory: +1 addendum (allowed), +2 ephemeral (allowed)` (show
  skipped/dropped when they occur). `ui/batch.py`: **always-printed stderr**
  diagnostic, independent of `show_*` flags — precedent `output_context_overflow`
  (~L367, "compaction alters what the model sees" rationale). Tests: §6.12
  turn-end (tool-less AND tool-loop turns receive final content; not on abort;
  missing method → no error), §6.7 fake-UI `output_hook_applied` dispatch.
- [ ] **PH.5 — Approval gate end-to-end: trust matrix, failure isolation, session propagation**
  Spec: §4.9 (resolved: **zero new wiring**). The gate (from PH.1) calls
  `agent._approval_handler` with `kind="hook"`, `label = pipeline hook <plugin>
  (<lifetime>)`, `preview` = contribution content (+ `plugin:`/`lifetime:`
  summary line). Existing `cli/chat.py` `ui.confirm_approval` wiring + Session
  propagation already reach every agent; git tool already exercises `kind="git"`
  through the same channel. Verify the interactive approval panel renders
  `kind="hook"` previews sensibly — a `kind`-specific header string is a
  display-only tweak, flag it in the commit. Tests: §6.6 end-to-end
  (auto_approve→allowed no handler call; untrusted+handler True/False;
  untrusted+no handler (batch)→dropped; **gate applies to ephemeral too**);
  §6.11 failure isolation (`on_user_message` raising → turn completes w/ warning,
  no contribution); §6.14 approval handler propagates to spawned agents,
  `aclose()` drains every agent's hooks.
- [ ] **PH.6 — Demo plugin hooks (`examples/plugins/demo/yoker_plugin_demo`)**
  Spec: §7. New `hooks.py` in the demo package: `TurnCounterHook`
  (observation-only — logs prompts in `on_user_message`, response length in
  `on_turn_end`; demonstrates no-contribution path + `getattr` guards) and
  `AddendumDemoHook` (stored contribution
  `{"role": "user", "content": "<demo-addendum>...</demo-addendum>"}` +, behind a
  second flag, an ephemeral one — demonstrates both lifetimes AND the gate
  end-to-end). **Config lives in `tools.py` (NO `config.py` in the demo —
  verified):** extend `DemoPluginConfig` there with `demo_addendum: bool = False`,
  `demo_ephemeral: bool = False`; factories return `None` when disabled (the
  factory/opt-out pattern). Register `hooks=[...]` in `__YOKER_MANIFEST__`.
  Demo README: enabling, the gate prompt, trusting via `auto_approve`. Demo is
  load-trusted but NOT in `auto_approve` → the user sees the gate working.
  Note: `tests/conftest.py` installs the demo plugin — manifest change must not
  break existing demo tests.
- [ ] **PH.7 — Docs, CHANGELOG, full-matrix verification**
  Spec: §8, §11. `docs/plugins.md` — "Pipeline Hooks": manifest field, factory
  contract, both lifetimes (spell out the exact-prefix cache trade-off), approval
  gate + the TWO trust levels (`[plugins.trusted]` vs `[plugins.hooks]
  auto_approve`), `HookAppliedEvent`, `<system-reminder>` content convention,
  `aclose` lifecycle, trust note. `AGENTS.md` — module map (`core/hooks.py`) +
  one architecture paragraph (extension point, fail-safe + gated contract).
  `README.md` — plugin capabilities: tools / skills / agents / **hooks** / config.
  `CHANGELOG.md` — Unreleased (→ 0.14.0): Added — Plugin pipeline hooks (both
  lifetimes, approval-gated by default, `HookAppliedEvent`). Gates: `make check`
  AND `make test-all` (3.11–3.14) green. After this lands unreleased on master,
  `../yoker-memory` is built against it (see `analysis/yoker-memory-plan.md` §2;
  umbrella entry "yoker-memory" in Other Deferred Items below).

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
- [ ] **Major docs/ content update** — the docs build is verified clean, but docs/ CONTENT has not been systematically updated against recent releases (no docs/ content commits in recent git history). Schedule a full content refresh after the 0.12.0 release, ideally alongside the analysis/ corpus consolidation so both reflect the same current-state picture. Owner remark at 0.12.0 Gate 1.

### Agent Behavior & Instructions

- [ ] **Agent lifecycle management — spawn mode, per-type limits, terminate tool, and best practices**
  - After the fix to keep spawned agents alive (fixed 0.11.0), agents now spawn new agents until the session limit is reached, then fall back to sending messages. However, agents of a needed type may never have been spawned, leaving no active agent to send messages to. The agent lifecycle needs explicit controls and guidance.
  - **Fix (multi-part):**
    1. **Spawn mode flag** — add a `keep_alive` (or similar) boolean parameter to the `agent` (spawn) tool. When `True`, the agent persists in the active map for follow-up `send_message` calls (current behaviour). When `False`, the agent is a single-shot sub-agent that is automatically released after its first response (the old "fire-and-forget" behaviour). Default: `False` (single-shot) to prevent agents from consuming the agent limit unnecessarily.
    2. **Best practices & instructions** — update agent/system prompt guidance on when to use single-shot vs. keep-alive spawning, how to plan agent usage to avoid hitting limits, and when to prefer `send_message` to an existing agent over spawning a new one. Include examples of optimal multi-agent workflows.
    3. **Per-type agent limit** — consider a configurable per-type (agent definition) limit on concurrently active agents, so the global limit isn't exhausted by spawning many agents of the same type while a different type is needed.
    4. **Terminate tool** — add a `release_agent` (or `terminate_agent`) tool that lets the parent agent explicitly release a keep-alive agent when it's no longer needed, freeing the slot for other agents.
    5. **Other considerations:**
       - Auto-release keep-alive agents after a configurable idle timeout (no messages for N turns)
       - Surface active agent count and remaining capacity in the agent tool's result, so the LLM can make informed spawning decisions
       - Surface which agent types are already active (and their IDs) to help the LLM choose `send_message` over spawning a duplicate
  - **Priority:** High
  - **Severity:** High — agents hit the limit before spawning the right types, breaking multi-agent workflows
  - **Update 2026-09-03:** parts 1 (`ephemeral` spawn flag), 4 (`release_agent` tool) and the core of 2 (best-practice guidance in the agent tool descriptions, incl. fresh-context and slot-cost wording — `5a8932a`, shipped 0.11.0 + 0.12.0) are done. Still open: per-type limits (3), idle-timeout auto-release and capacity/type surfacing in results (5).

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
- [x] **Tool args: scalar type coercion at dispatch (stringified integers from GLM/Ollama)**
  - Evidence (`bug-report-session.jsonl`, archiku/hq session 2026-09-11): the model emitted stringified scalar arguments on several calls — `{"limit": "100"}`, `{"offset": "1", "limit": "120"}`, `{"offset": "578", "limit": "24"}` — all rejected by `read` with "offset/limit must be an integer" (4 hard failures across 2 sessions), while identical calls with true integers succeeded. Same session: `search` accepted string `context_before`/`context_after` — strict typing is inconsistent tool-to-tool.
  - 0.12.0 already handles the nested-object variant of this degradation (changelog: `'{"TEST": "foo"}'`); scalars were left uncoerced.
  - **Fix:** at the single dispatch/validation choke point, coerce strings to the declared JSON-schema scalar type (int/float/bool) before validation, uniformly across tools; if coercion is impossible, fail loud with the received type in the message ("limit must be an integer, got str '100'").
  - **Priority:** Medium — 4 wasted hard failures + retries in one dogfooding session; model-dependent, will recur
  - **Severity:** Low–Medium — fail-loud is safe, but the failure is spurious
  - **(2026-09-15: done — schema-aware per-value argument coercion at dispatch, commit `41296ec`; legit JSON-string payloads pass through verbatim. See CHANGELOG Unreleased.)**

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
- [x] **Interactive UI: generic tool-result preview on success lines** (source: feedback-basset.md, 2026-09-16) — **DONE 2026-09-16, pulled into 0.13.0 by owner decision** (small enough to be cleanup-adjacent; CHANGELOG Unreleased → Added)
  - Plugin/read-style tools that return a plain `str` render only `✓ Success (N chars)` — the result is invisible to the owner (it went to the model only). Extend `InteractiveUIHandler.output_tool_result` to render a compact preview of the result string on success: first 1–3 lines, middle-collapsed via `truncate_content_preview`, keeping the char count.
  - **Owner decisions (2026-09-16):**
    1. **Suppress the preview when a `ToolContentEvent` follows for the same call** — tools setting `content_metadata` would otherwise render twice (agent-facing result + rich block). Note: `ToolContentEvent` fires after the result event, so suppression needs lookahead/state in the UI or bridge.
    2. Compact by default; fine-tune via config only if noise annoys the owner in practice.
    3. Preview lines must be Rich-escaped (shared `escape_rich_markup` in `ui/formatting.py` — lands with the filename-escaping fix).
  - Respect `show_tool_calls` gating + `ContentDisplayConfig`; failures already render fully (`_print_error`). Composes with the plugin-side `content_metadata` mechanism (dual-audience `ToolResult`). BatchUIHandler already prints 50-char detail — closes interactive/batch parity.
  - **Priority:** Medium — post-0.13.0 (new UI feature; convergence mode keeps 0.13.0 to cleanup + compaction fixes)
- [ ] **Tool-call progress indicator `[#Turn/#Request/#ToolCall]` next to the timestamp** — scrolling bursts of tool calls give no sense of position or volume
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

- [ ] **M.8 Image-ref calibration poisoning: phantom context gauge + phantom compaction trigger (deferred 2026-09-22)**

  Investigated 2026-09-22 (owner-confirmed mechanism, no fix this session — 0.13.0 convergence mode; full trace below so no re-investigation is needed).

  - **Symptom:** during the bpmn-tools render-refinement session, the interactive gauge showed `82.2K/125K` at turn end (13:32:51), and after the next turn (plain git-commit + `make check` work, ~10–15K tokens of content) showed `25.7K/125K`. No compaction panel was shown. Looks like a silent compaction / "fresh context"; it is neither.

  - **Root cause:** interaction between the **image send-once contract** and the **self-correcting calibration model**.
    - Tool-result image refs are file *paths* (`src/yoker/builtin/read.py` — the file is never decoded; the ref rides on the tool-result message and the **Ollama backend serializes it to base64 in the submitted request**). The estimate (`char4` in `_estimate_tokens` / `_context_gauge`) counts only `content` + `thinking` + `tool_calls` — **image payloads are invisible to char4** — but the **server's `prompt_eval_count` / `input_tokens` includes the base64 image tokens**.
    - `_capture_calibration(agent, input_tokens)` (`src/yoker/core/_processing.py`, called after every LLM call at ~line 342) re-derives `fixed = server − ratio × char4`. On a capture from a request that carried an image, the image tokens are structurally absorbed into **`agent._context_fixed_tokens`**, inflating every later estimate (`fixed + ratio × char4(view)` — the gauge) with tokens that are not in the view.
    - On the next request the stale image ref is stripped from the view by `_strip_stale_images` (`src/yoker/context/manager.py` ~line 782 — stateless send-once: a tool result keeps its `images` only when it appears after the most recent assistant message). The following capture is image-free → `fixed` re-derives cleanly → gauge collapses (82.2K → 25.7K). **No compaction ran** — correct, since the strip is a projection rule (no `pruned` flags, no `ContextOverflowEvent`/panel; the no-op suppression only fires when a pipeline pass flagged nothing).

  - **Impact 1 (cosmetic, observed):** gauge sawtooth — inflates on image-bearing turns, collapses on the next.
  - **Impact 2 (dangerous):** the same inflated estimate is the **trigger** of `_manage_context_overflow` (`src/yoker/core/_processing.py` ~line 503). A session whose loop reads/renders a fresh image every turn rides a calibration sawtooth that can cross `context.max_tokens` on phantom tokens → the compaction pipeline flags real history as `dropped` for tokens that would never be submitted again — and the panel then launders it as a legitimate overflow.
  - **Aggravator (unconfirmed hypothesis):** `glm-5.3-flash:cloud` is an Ollama *cloud* model; an unstable/cache-discounted `prompt_eval_count` across identical prefixes would poison calibration in both directions.

  - **Agreed fix direction (owner + agent, deferred):** decouple the two mechanisms through the token-estimation channel — **compaction must only ever react to tokens it can see (char4) and control** (images are invisible to char4 and owned by send-once, not compaction):
    1. **Calibration gate** in the processing loop: if the submitted view carried `images` (cheap single pass where the submission is built), skip `_capture_calibration` for that response (no `fixed` re-derivation, no ratio update). Next image-free capture self-corrects; the phantom trigger becomes structurally impossible (over-cap estimate then ⇒ real text ⇒ pipeline run is genuinely correct).
    2. **Telemetry:** record image count alongside `input_tokens` on the `llm_call` usage record (`src/yoker/usage/logger.py::log_call_usage`) so an image sawtooth is diagnosable in `~/.yoker/usage.jsonl`.
    3. **Deliberately NOT chosen:** surfacing the image strip via the compaction UI panel (owner's first instinct, rejected after analysis: the strip re-fires on every subsequent `get_context()` → needs dedup + a new event/bridge/handler path inside a projection getter that must stay byte-deterministic; it would explain the symptom but leave the trigger defect, and be noise in image-heavy loops). The read tool result already tells the model "visible on this request only".
    4. **Possible follow-up:** synthetic per-image token weight so the gauge is truthful *during* image-bearing turns (post-gate direction of error is under-count — the safe one).

  - **Ground-truth check that would confirm (not run — bpmn-tools context/ and `~/.yoker/usage.jsonl` were outside this session's allowed paths):** `grep '"kind":"compaction"' ~/.yoker/usage.jsonl` in the 13:30–13:45 window (none expected between the two status lines) + `input_tokens` sawtooth in `llm_call` records (≈56K delta ≈ the image) + `pruned` flags in that session's JSONL under `../bpmn-tools/context/`.

  - **Tests to write when picked up:** calibration skipped when submission carries images (**done 2026-10-03** — `tests/test_context_overflow_detection.py::TestCaptureImageGate`); gauge stays stable across a strip (**done** — covered by the skip + existing strip tests); no compaction under cap with an image-bearing turn (**done** — gate test asserts the poisoned estimate is never produced); compaction still fires on genuinely-over-cap text (**done** — existing pipeline tests, `make check` green).
  - **2026-10-03 M.8 item 1+2 IMPLEMENTED (gate + telemetry):** `core/_processing.py` — `_submission_image_count()` counts send-once refs in the submitted view; `_chat_stream` records `agent._context_submission_image_count` per request; `_capture_usage()` gates `_capture_calibration` (skips the whole capture — `fixed` re-derivation AND delta learning — when the request carried images; `getattr(..., 0)` handles pre-first-submission agents); `usage/logger.py::log_call_usage` records `detail={"images": n}` on image-bearing `llm_call` records. Item 3 (no UI-panel surfacing) and item 4 (synthetic per-image gauge weight) remain as designed. Item 1's remaining half: item 4 gauge under-count during image turns is now the only residual (safe direction).
  - **Priority:** Medium — correctness of the 0.13.0 flagship feature (compaction) in image workflows; gauge cosmetics otherwise

- **2026-10-03 follow-up (live failure, instructions fixed):** batch-read test (image1.png + image2.png in one tool-call turn) confirms the strip rule is CORRECT for parallel reads — all images arrive attached on the next request. The live owner-observed failure was model-side: an agent did not describe all batch images in its response and afterwards believed it had received only the last one. Mitigation landed today (text-only): batch-aware summarization guidance in both surfaces — `src/yoker/builtin/read.py` tool-result text ("If multiple images are attached on this request, describe all of them in this response, not only this one.") and the `# Image Reads` env block in `src/yoker/context/basic.py` (batch request = single chance to see them together; batch reads to compare images; sequential reads → describe each before the next call). Sequential-read strip cliff (option A: strip boundary = last assistant message with non-empty content) remains deferred; new wording deliberately neutral so option A can land later without text churn.

- [ ] **M.9 Unit-based age semantics for stub gates (`min_age_rounds`) (deferred 2026-11-03)**
  - Migrate the stub-stage age gates from completed turns to compaction rounds (`min_age_turns` → `min_age_rounds`; one round = an assistant tool_calls frame + its results — the existing `_atomic_units()`). Rationale discussed with owner 2026-11-03: turns vary wildly in length (1..30+ rounds), so a turn is a poor recency ruler; unit-based age is smooth instead of flipping whole turns from protected to stubbable at the completion cliff (a long in-flight turn is age 0 as a block, then age 1 ALL AT ONCE when the final prose lands).
  - **Counterintuitive trade to keep in mind:** unit-gating stubs MORE within a turn, not less — turn-gate 1 spares every round of the in-flight turn; a unit-gate of 2 spares only the last 2 rounds. Default must be tuned from real telemetry (persisted compaction run reports — how often/deep cutoff goes), NOT hand-guessed.
  - **Done first (2026-11-03, prerequisite):** `force_stub_tool_results` got the turn-based fence (`min_age_turns`, default 1 — never stub the in-flight turn's results), fixing the mid-turn fresh-skill-output destruction. The unit migration retunes BOTH stub stages; ship after 0.13.0 with telemetry in hand.
  - **Priority:** Low-Medium — refinement; the turn-fence already removes the acute failure class
### S.1: Secure API Key Storage with Keyring

- [ ] **S.1 Secure API Key Storage with Keyring** — use Python `keyring` library; during bootstrap wizard store via keyring; fallback to config file if unavailable; support all providers

### 7.1-7.3: Plugin Config Registration

**Plan (owner-validated 2026-09-13):** see session design "Plugin Tool Config Bootstrap" — bootstrap probe via Clevis (`BootstrapConfig` = plugins-only schema) → import plugin manifests → `config_class` collected → dynamic `ToolsConfig`/`Config` subclasses → single normal Clevis load of the augmented schema → `_build_tool_context` resolves plugin tool config from `config.tools.<plugin>.<tool>`. Demo plugin (`yoker_plugin_demo`) implements + documents the feature. No Clevis changes required (pending spike on unknown-table tolerance). Loader consolidation is **M.6**, not part of this.

- [ ] **7.1 Plugin Config Registration System Design** — analyze Clevis `register_field` mechanism; design plugin config registration API; document flow. **(2026-09-13: design settled — see "Plugin Tool Config Bootstrap" plan; Clevis needs no `register_field` extension; remaining work is implementation only, tracked as 7.2.)**
- [x] **7.2 Plugin Config Bootstrap — manifest-declared `config_class`, injected into ToolsConfig at load time** — plugins declare one typed `ToolConfig` subclass hierarchy in `PluginManifest.config_class`; bootstrap probe loads `plugins.packages` via Clevis, imports plugin manifests, builds an augmented `ToolsConfig` subclass with one field per plugin, and the single normal Clevis load populates typed instances reachable as `config.tools.<plugin>.<tool>`. **Depends on:** 7.1 (done). **(2026-09-13: implemented on `feature/plugin-config-bootstrap` — probe + discovery + schema augmentation in `config/plugin_bootstrap.py`, wired into all four loaders, plugin-first `ctx.config` resolution in `_processing.py`, plugin-tool enabled gating in `tools/registry.py`; demo plugin `yoker_plugin_demo` ships `DemoPluginConfig`/`EchoToolConfig`; spike regression `tests/test_spike_plugin_config.py` kept.)**
- [ ] **7.2-followup Source-plugin tool config not bootstrap-augmented** — `yoker run` source plugins (agent.toml-declared sources) load after the trust gate, so their tool config is not bootstrap-augmented and comes with defaults. Extending the augmentation to source plugins requires reading their manifests before/during the config load without weakening the trust-gate ordering invariant. **Depends on:** 7.2 (done)
- [ ] **7.3 Consolidate WebGuardrailConfig Classes** — remove duplication; create unified class. **Depends on:** 7.2

### Other Deferred Items

- [ ] **3.4 Configurable Components Infrastructure** — base classes (SetMetadata, ComponentSet, ComponentLoader); resolution strategy; directory structure. See `analysis/configurable-components-design.md`
- [ ] **3.6 Skills Sets Implementation** — create skills/sets/default/ and skills/sets/minimal/; implement SkillLoader with set support. **Depends on:** 3.4
- [ ] **3.7 Agent Sets Implementation** — create agents/sets/default/; implement AgentLoader with set support. **Depends on:** 3.4
- [ ] **3.9 Lazy Loading Implementation** — LazyToolRegistry, LazySkillLoader, core tools set. **Depends on:** 3.4, 3.5, 3.6, 3.7
- [ ] **2.13.1 Local WebSearch Backend** — LocalWebSearchBackend using DDGS library (offline-first)
- [ ] **2.13.2 Local WebFetch Backend** — LocalWebFetchBackend using httpx + Trafilatura (full control)
- [ ] **R.1 Hermes Agent Comparison** — research Hermes architecture; compare to Yoker; document findings
- [ ] **F.1 Multi-Agent Chat Room Demo** — handled by ../yoker-chat
- [ ] **MBI-007 7.8.7 ListAgents tool** — session-injected tool returning (name, status) for active agents
- [ ] **MBI-003 3.7 Auto-generate functions for detected skills/agents** — deferred per design doc section 10
- [ ] **Evaluate basic instructions** — review examples like https://github.com/multica-ai/andrej-karpathy-skills/blob/main/CLAUDE.md
- [ ] **`yoker init` config generation option** — option to generate config that only includes default overriding values
- [ ] **yoker-memory** — long-term memory for yoker agents: background extraction of durable user facts from every prompt, stored memory addendum appended to each user message (approval-gated until trusted via `[plugins.hooks] auto_approve`), `recall` tool. **Fully designed 2026-12-06 — build docs:** `analysis/pipeline-hooks.md` (yoker-side generic plugin pipeline hooks, the 0.14.0 feature, implement FIRST) + `analysis/yoker-memory-plan.md` (the package, built against the unreleased yoker via editable path dep). All design decisions owner-ruled and locked — do not re-litigate, see the docs' decision tables. **(2026-12-06: the yoker-side seam is broken down into session-sized items PH.1–PH.7 at the TOP of the Backlog — work those first, always the top-most unchecked item; this entry remains the umbrella for the `../yoker-memory` package itself, which is built only after PH.7.)**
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
