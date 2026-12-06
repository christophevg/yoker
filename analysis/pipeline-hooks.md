# Plugin Pipeline Hooks — Design & Implementation Spec (yoker 0.14.0)

**Status:** owner-approved design, ready for implementation.
**Revised 2026-12-06 after owner review:** contributions carry a plugin-chosen lifetime
(stored addendum AND ephemeral block — yoker imposes no policy), an approval gate
(default ON, config trust opt-out), `HookAppliedEvent` with UI display in both handlers,
per-agent applicability DEFERRED (hooks are global), and no deprecation of existing host
hooks (§10).
**Review round 2 (2026-12-06, code-verified):** agent stores hooks as
`(source, hook)` pairs (gate needs the plugin name); gate returns
`(full list with outcomes, approved subset)` — the event carries the FULL list
(§3.1/§3.4); `EVENT_CLASS_MAP` lives in `events/recorder.py` (§4.7); approval
wiring resolved to zero-change reuse of `_approval_handler` with `kind="hook"`
(§4.9); frozen `HookAppliedEvent` with explicit `type=` (§3.4); ephemeral
`system`-role backend caveat documented (§3.1, §9).
**Motivating consumer:** `yoker-memory` (see `analysis/yoker-memory-plan.md`) — but the
mechanism is fully generic: any plugin can observe/augment the prompt pipeline.
**Release vehicle:** lands unreleased on master (post-0.13.0); ships in **0.14.0**
together with the first yoker-memory implementation (built against a source reference
of this unreleased codebase).
**This document is self-contained** — no prior session context is required.

---

## 1. Goal

Give plugins a **generic, typed hook** into the agent processing pipeline. A hook can:

1. **Observe** every user message (`on_user_message`) — fired BEFORE the user message is
   committed to stored history.
2. **Inject messages of the plugin's choosing, with the plugin's chosen lifetime:**
   - **Stored addendum** — merged into the user's message *before* storage: the
     transcript records exactly what the model saw; the message prefix (the user's raw
     text) stays verbatim; server prefix-cache reuse is preserved (§2.3).
   - **Ephemeral block** — appended to the *submitted view* for this turn only: never
     stored, never persisted, invisible to compaction by construction.
   Both lifetimes may be combined by one plugin in one turn. **Yoker imposes no
   lifetime policy — the plugin chooses** (owner ruling 2026-12-06).
3. **Safeguard — approval gate (default ON):** hook contributions from an untrusted
   plugin require explicit user confirmation (allow / skip) before they reach the model;
   trusted plugins (config) inject directly; in non-interactive modes (no approval
   handler) untrusted contributions are **dropped** — fail-safe, the same law as
   protected-file writes and git operations: no human → no untrusted action.
4. **Observe the turn result** (`on_turn_end`) — reserved so response analysis can be
   added by plugins later with no further core change.
5. **Own background resources** (`close`) — awaited from `Agent.aclose()` so a hook can
   drain fire-and-forget tasks before the session ends.

### Non-goals (explicit)

- **No lifetime policy imposed** — stored and ephemeral are both first-class,
  plugin-chosen (this was the owner's core correction; yoker is mechanism, not policy).
- **No rewriting of the user's text** — stored addenda are appended after the verbatim
  user message; the raw text is always a byte-exact prefix of the merged message.
- **No per-agent applicability machinery** — deferred by the owner pending real-world
  experience. Hooks instantiate and run for **every agent** (primary + subagents).
  Plugins that later need scoping will drive the design from evidence.
- **No deprecation of the existing host hooks** (`tool_args_hook`,
  `on_context_overflow`, `_approval_handler`) — different trust class and powers (§10).
- **No new plugin-config machinery** beyond `HooksConfig.auto_approve` (§3.3).

---

## 2. Evidence: why this design (verified against the codebase)

### 2.1 The prompt path — and where the seam moves

```
REPL / yoker run / batch / Python API / do() / subagent briefs
  → agent.process(message)                     (core/__init__.py — universal entry)
    → process_message(agent, message)          (core/_processing.py — the pipeline)
      → emit(TurnStartEvent(raw_message))       (observation, one-way)
      → [NEW SEAM] hooks fire on_user_message(agent, raw_message)
        → contributions collected + validated  (fail-safe per hook)
        → [NEW] approval gate: trusted → allow; interactive → ask allow/skip;
                batch/no handler → drop untrusted
        → emit(HookAppliedEvent(outcomes))      (audit, §3.4)
        → [NEW] merged = raw_message + approved stored addenda
      → agent.context.start_turn(merged)        (user msg enters STORED history)
      → _process_message_loop (per LLM call):
          → _manage_context_overflow(...)       (estimate over view + ephemeral)
          → _chat_stream(agent)                 (submits get_context() + ephemeral)
```

**Why the seam is before `start_turn`:** the addendum is an amendment to the user's
message — it must be approved and merged *before* the message is committed. A skipped
addendum then never touches stored history; an approved one is stored atomically with
the turn (no history rewrite, no resume ambiguity).

### 2.2 The precedent: yoker already uses this hook shape three times

| Existing mechanism | Shape | Where |
|---|---|---|
| `tool_args_hook` | per-agent callable `(name, args) → args\|None`, fail-safe on error, session-propagated | `Agent.__init__` / `Session._create_agent` |
| `on_context_overflow` | hook returns a **validated** replacement message list (`_validate_hook_output`) | `process_message` (ships as `None`) |
| `_approval_handler` | wired by the CLI, propagated to subagents; absent in batch → destructive ops blocked | `cli/chat.py` / `Session` |

Pipeline hooks generalize the dispatch *style* (typed protocol, fail-safe, optional
methods via `getattr`); the approval gate reuses the `_approval_handler` *channel*.

### 2.3 The two invariants + the cache analysis (owner-driven correction)

**M.8 calibration discipline.** `_capture_calibration` learns
`fixed + ratio × char4(view)` from the server's `input_tokens`. Whatever the server
sees must be in the char4 basis, or the difference is absorbed into `fixed` — the
phantom-token poisoning class (TODO.md M.8). With the reordered seam:

- **Stored addenda are inside the stored user message** → `get_context()` includes
  them → estimate and calibration are correct **automatically, zero special handling**.
- **Ephemeral blocks must be added explicitly** to BOTH the overflow estimate
  (§4.6.3) and `_capture_calibration`'s char4 (§4.6.4). This remains a mandatory
  correctness test (§6).

**View determinism.** `get_context()` is a deterministic projection of stored state
("same stored state → byte-identical view" — the prefix-cache stability invariant).
Stored addenda preserve it trivially (they are stored state). Ephemeral blocks are
appended at the view END — the prefix stays identical; the block is per-turn by design.

**Prefix-cache analysis (why both lifetimes exist).** Ollama-style caching is
**exact-prefix**. An ephemeral block injected every turn makes the submitted sequence
diverge at the first augmented user message — the reusable prefix never grows past it,
and the tail is re-processed (re-billed) every turn. A stored addendum is part of the
stored message: the next turn's prefix includes it verbatim → full reuse. This is the
trade the plugin must make (freshness/no-accumulation vs cache/cost) — **yoker exposes
both and chooses nothing** (owner ruling 2026-12-06).

### 2.4 Why the UI layer is not the hook point

`UIHandler` is the presentation layer (`output_*`/`stream_*`/`get_input`); `UIBridge`
dispatches one-way to the UI. `get_input()` returns raw text that the REPL passes
unmodified to `agent.process()`. `yoker run`, batch, the Python API, `do()` and
subagent briefs bypass the UI entirely. Layer separation (`ui/` = presentation only)
is a documented invariant. The UI *displays* hook activity (§3.4, §4.6) — it never
*mediates* the prompt path.

### 2.5 The approval channel (evidence)

`_approval_handler` is wired by the CLI for interactive mode, propagated by `Session`
to spawned agents, and absent in batch — batch currently *blocks* destructive
operations for exactly this reason. The contribution gate rides the same channel with
the same fail-safe law. **Resolved on-site (2026-12-06):** the existing handler
signature is `async (label: str, preview: str, kind: str = "file") -> bool`, wired via
`ui.confirm_approval` in `cli/chat.py` (line 259) and propagated by `Session` to every
agent — it **can carry hook approvals unchanged**: `kind="hook"`, `label` =
`plugin <name>: <lifetime> contribution`, `preview` = the contribution content (+
`plugin`/`lifetime` summary line). **Reuse, no sibling handler, no new wiring** —
the gate calls `agent._approval_handler` the same way the path guardrail and git
tool do. The contract remains pinned by tests (§6) regardless of wire choice.

---

## 3. Public API

### 3.1 `PipelineHook` protocol + helpers — new module `src/yoker/core/hooks.py`

```python
"""Plugin pipeline hooks: typed observation/contribution to the turn pipeline."""

from typing import Any, Protocol, TYPE_CHECKING

if TYPE_CHECKING:
  from yoker.core import Agent

# Roles allowed in contributions. A "tool" role would be an orphaned tool result
# (no matching tool_call — some backends reject the request); "assistant" could carry
# dangling tool_calls. Only "user"/"system" are safe to append. ("user" is the
# established choice — the framework's skill-discovery block is a user message.)
# CAVEAT for ephemeral "system" blocks: they are appended at the view END (§4.6.2),
# AFTER the primary system prompt — some backends/chat templates only render the
# first system message or mishandle trailing ones. Plugins targeting wide backend
# compatibility should prefer role "user" for ephemeral blocks; "system" is allowed
# (owner-approved v1 surface) but backend behavior must be verified per target.
CONTRIBUTION_ROLES = frozenset({"user", "system"})


class PipelineHook(Protocol):
  """Typed hook into the agent processing pipeline.

  Declared via ``PluginManifest.hooks`` (list of *factories*). A factory is
  ``Callable[[Config], PipelineHook | None]`` — called once per agent at
  construction with the agent's resolved Config; returning ``None`` opts out
  (config-based opt-out only — per-agent applicability is deliberately NOT
  provided in v1; hooks run for every agent).

  Dispatch is fail-safe: a missing, raising, or invalid-returning hook never breaks
  a turn — its contribution is skipped with a warning (same contract as
  ``tool_args_hook``). Optional methods are dispatched via ``getattr``.
  """

  async def on_user_message(self, agent: "Agent", message: str) -> list[dict[str, Any]] | None:
    """Called once per turn, BEFORE the user message is stored. Receives the RAW
    user message. May return a list of contributions:

      [{"role": "user", "content": "...", "ephemeral": bool}, ...]

    - ``ephemeral`` absent/False → STORED ADDENDUM: requires role "user";
      appended to the raw message (after it, verbatim prefix preserved) BEFORE
      ``start_turn`` — transcript-faithful, prefix-cache friendly.
    - ``ephemeral`` True → EPHEMERAL BLOCK: role "user" or "system"; rides the
      submitted view for this turn only, never stored/persisted.
    - Approval gate: untrusted plugins are confirmed per turn (allow/skip) in
      interactive mode; dropped in batch mode (§3.3).
    Return None/[] for no contribution. Must be fast (awaited inline).
    Validation failures drop the whole hook's contribution with a warning."""
    ...

  async def on_turn_end(self, agent: "Agent", content: str) -> None:
    """Optional: final assistant content on normal completion (not abort/timeout)."""
    ...

  async def close(self) -> None:
    """Optional: called once from ``Agent.aclose()``. Drain background tasks.
    Exceptions are logged, never propagated."""
    ...


async def collect_hook_contributions(agent: Any, message: str) -> list[dict[str, Any]]:
  """Call every hook's on_user_message; validate + tag + concatenate.

  Tagging source: the agent carries hooks as (source, hook) PAIRS (§4.5) —
  ``agent._pipeline_hooks`` is ``list[tuple[str, Any]]`` where ``source`` is
  the plugin package name from ``PluginComponents.source``. Each returned
  dict is tagged ``plugin=<source>`` — the gate (§3.1) reads that tag to check
  ``config.plugins.hooks.auto_approve``. Per-hook failures are isolated
  (log + skip hook). Validation: dict with role in CONTRIBUTION_ROLES,
  non-empty str content, no ``tool_calls`` key; stored contributions
  (ephemeral falsy) must have role "user". One invalid item drops that hook's
  whole contribution (fail-safe)."""

async def apply_contribution_gate(
  agent: Any, contributions: list[dict]
) -> tuple[list[dict], list[dict]]:
  """Approval gate. Per contribution:
  - plugin in ``config.plugins.hooks.auto_approve`` → outcome "allowed"
  - approval handler present → interactive allow/skip → "allowed" | "skipped"
  - no handler (batch / non-interactive) → "dropped" (fail-safe)
  Returns ``(contributions, approved)`` — the FULL list with per-item
  outcomes recorded on each dict, PLUS the approved subset ready to apply.
  The full list is what HookAppliedEvent carries (§3.4): skipped/dropped
  entries are audit data — the event fires even when everything was
  rejected. Gate errors are isolated (treat as "dropped")."""

def merge_stored_contributions(message: str, approved: list[dict]) -> str:
  """merged = raw_message + "\\n\\n" + each approved stored content, in
  contribution order. The raw message is always a byte-exact prefix."""

async def emit_turn_end_hooks(agent: Any, content: str) -> None:
  """Optional-method dispatch of on_turn_end; per-hook fail-safe."""
```

### 3.2 Manifest declaration — `src/yoker/plugins/manifest.py`

```python
@dataclass
class PluginManifest:
  ...
  hooks: list[Callable[..., Any]] = field(default_factory=list)
  """Hook FACTORIES provided by this plugin. Each is
  ``Callable[[Config], PipelineHook | None]`` — called once per agent at
  construction with the agent's resolved Config. Return None to opt out.
  Hooks see every user prompt and can add content to the model's input:
  same trust class as plugin tools — and their contributions are approval-gated
  by default (§3.3)."""
```

Re-export `PipelineHook` from `yoker.plugins` for author convenience.

### 3.3 Hook trust config — `src/yoker/config/__init__.py`

```python
@dataclass
class HooksConfig:
  """Pipeline-hook contribution trust.

  Attributes:
  auto_approve: Plugin package names whose contributions bypass the
    per-turn user confirmation. Default: empty — every plugin's
    contributions are confirmed interactively (or dropped in batch).
  """
  auto_approve: tuple[str, ...] = field(default_factory=tuple)

# inside PluginsConfig:
  hooks: HooksConfig = field(default_factory=HooksConfig)
```

TOML:

```toml
[plugins]
enabled = true
packages = ["yoker_memory"]
trusted = { yoker_memory = true }   # load-trust (tools/skills/agents/hooks visible)

[plugins.hooks]
auto_approve = ["yoker_memory"]     # injection-trust (contributions skip the gate)
```

**Two distinct trust levels, by design (owner ruling):** load-trust
(`[plugins.trusted]`) gates whether plugin code loads at all; injection-trust
(`auto_approve`) gates whether its contributions reach the model without per-turn
confirmation. A user may trust a plugin's tools but still want to approve its prompt
injections.

### 3.4 `HookAppliedEvent` — `src/yoker/events/types.py`

```python
class EventType(Enum):
  ...
  HOOK_APPLIED = auto()

@dataclass(frozen=True)                 # matches every existing event (Event is
class HookAppliedEvent(Event):          # frozen, kw_only=True; carries type=EventType)
  """Emitted once per turn, AFTER the contribution gate, when ANY hook produced
  contributions (even if all were skipped/dropped — that is exactly the audit
  information). Follows the ContextOverflowEvent pattern: the audit record of a
  divergence between what the user typed and what the model saw.
  """
  contributions: list[dict[str, Any]]   # list is still mutable inside — fine
  # each: {"plugin": str, "ephemeral": bool, "content": str,
  #        "outcome": "allowed" | "skipped" | "dropped"}
```

Registered in `EVENT_CLASS_MAP` — **note: it lives in `src/yoker/events/recorder.py`
(line 44), not `types.py`** — add `EventType.HOOK_APPLIED: HookAppliedEvent` there
(required for `deserialize_event` round-trips; this is a separate file touch often
missed). `EventRecorder` captures it with zero extra wiring (`serialize_event` =
`asdict`). Sub-agent events are wrapped in `SessionEvent` by the existing session
plumbing.

### 3.5 Example — plugin with a hook

```python
# <package>/yoker/__init__.py
from yoker.plugins import PluginManifest
from <package>.config import MyConfig
from <package>.hooks import MyHook

def make_hook(config):                       # factory: Config -> PipelineHook | None
  mc = config.tools.<package>                # typed config via config_class bootstrap
  if not mc.enabled:
    return None                              # config-based opt-out
  return MyHook(mc)

__YOKER_MANIFEST__ = PluginManifest(
  tools=[...],
  config_class=MyConfig,
  hooks=[make_hook],
)
```

---

## 4. Implementation — file by file

Line numbers are anchors from current master; they will drift — locate by the quoted
code, not by number.

### 4.1 `src/yoker/plugins/manifest.py` — one field (§3.2)

### 4.2 `src/yoker/plugins/loader.py` — collect factories

- `PluginComponents`: add `hooks: list[Any] = field(default_factory=list)`.
- In `load_plugin()`, after the tools line: `hooks = list(getattr(manifest, "hooks", []))`;
  pass to `PluginComponents`; extend the `plugin_loaded` log with `hooks=len(hooks)`.

### 4.3 `src/yoker/plugins/__init__.py` — re-export `PipelineHook`

### 4.4 `src/yoker/config/__init__.py` — `HooksConfig` (§3.3)

Add the dataclass + the `hooks` field on `PluginsConfig`. ~12 LOC.

### 4.5 `src/yoker/core/__init__.py` — Agent collects + owns hooks

In `Agent.__init__`, immediately after plugin consumption
(anchor: `loaded_plugins = list(load_plugins(self.config, self._cli_plugins))`,
~line 148):

```python
# Pipeline hooks: instantiate per agent via manifest-declared factories.
# Factory failure is isolated: log + skip (plugin inert, turn unaffected).
# Store (source, hook) PAIRS — the source (plugin package name from
# PluginComponents.source) is required downstream: collect tags each
# contribution plugin=<source> and the gate checks that name against
# config.plugins.hooks.auto_approve (§3.1). A bare hook list loses it.
self._pipeline_hooks: list[tuple[str, Any]] = []
for plugin in loaded_plugins:
  for factory in getattr(plugin, "hooks", []):
    try:
      hook = factory(self.config)
      if hook is not None:
        self._pipeline_hooks.append((plugin.source, hook))
    except Exception as e:
      logger.warning("pipeline_hook_factory_failed", plugin=plugin.source, error=str(e))
# Per-turn ephemeral augmentation (set/cleared by process_message; see _processing).
self._turn_augmentation: list[dict[str, Any]] | None = None
if self._pipeline_hooks:
  logger.info("pipeline_hooks_loaded", count=len(self._pipeline_hooks))
```

In `Agent.aclose()` (anchor ~751, after the process-task cancel block): drain hooks —
`await hook.close()` per `(source, hook)` pair, exceptions logged, never propagated.

`Session` needs **no changes**: `_create_agent` passes `plugins=`, so spawned agents
get their own hook instances; `Session.__aexit__` already awaits `aclose()` for all
agents → the drain at session end comes for free.

### 4.6 `src/yoker/core/_processing.py` — the seam (reordered; the sensitive part)

**4.6.1 Collect → gate → event → merge → store.** In `process_message()`, after the
`TurnStartEvent` emit and **before** `agent.context.start_turn(message)`
(anchor ~line 309):

```python
contributions = await collect_hook_contributions(agent, message)   # [] fast path
approved: list[dict] = []
if contributions:
  contributions, approved = await apply_contribution_gate(agent, contributions)
  # FULL list (with outcomes allowed/skipped/dropped) → the audit event (§3.4):
  await emit(HookAppliedEvent(type=EventType.HOOK_APPLIED, contributions=contributions), handlers)
agent._turn_augmentation = [c for c in approved if c.get("ephemeral")]
message = merge_stored_contributions(message,
                                      [c for c in approved if not c.get("ephemeral")])
agent.context.start_turn(message)     # ← existing call site, now receives `merged`
```

(Pseudocode-shape: keep it minimal and real in code; `contributions` empty ⇒ both steps
are no-ops and `message` is unchanged — byte-identical behavior.) **Auditability note:**
`TurnStartEvent` (emitted before the seam) carries the **raw** user message;
`start_turn` receives the **merged** one. The divergence between the two is exactly
what `HookAppliedEvent` records — the raw prompt stays auditable in the event log.
In the `finally:` block (anchor: `agent._turn_phase = None`), clear
`agent._turn_augmentation = None`.

**4.6.2 Submit.** `_chat_stream()` (anchor ~1092): unchanged from the earlier design —

```python
    messages = agent.context.get_context()
    aug = getattr(agent, "_turn_augmentation", None) or []
    if aug:
      messages = messages + aug     # appended at view END; new list, no mutation
    agent._context_submission_image_count = _submission_image_count(messages)
```

Stored addenda are already inside `get_context()` (they are part of the stored user
message) — nothing to do for them here.

**4.6.3 Overflow estimate (M.8, gate side).** In `_manage_context_overflow()`
(anchor ~596):

```python
  aug = getattr(agent, "_turn_augmentation", None) or []
  view = agent.context.get_context() + aug      # aug empty → plain view
  estimated = _calibrated_estimate(agent, view)
  if estimated is None:
    estimated = _estimate_tokens(view, agent._context_last_input_tokens)
```

**4.6.4 Calibration capture (M.8, capture side).** In `_capture_calibration()`
(anchor ~479): `char4_now = _estimate_tokens(agent.context.get_context() + aug, None)`
with `aug` as above. **Mandatory** — without it, ephemeral tokens are absorbed into
`_context_fixed_tokens` (the M.8 poisoning class). Stored addenda are covered
automatically (inside `get_context()`).

> **Amendment (implemented 2026-12-06, commit 0a7f263): the MagicMock trap — read
> `_turn_augmentation` via `agent.__dict__`, not plain `getattr()`.** §4.6.2–4.6.4
> originally specified `getattr(agent, "_turn_augmentation", None) or []`. On test
> doubles (MagicMock agents) that read is NOT fail-safe: plain attribute access
> auto-creates a truthy child Mock, and the Mock's `__radd__` silently yields an
> EMPTY iterable — the seam then computed `view = get_context() + aug` as a
> zero-length augmentation, zeroing the char4 estimate and poisoning the M.8
> calibration (29 overflow tests red before the fix). The shipped implementation
> therefore reads `agent.__dict__.get("_turn_augmentation") or []` — production
> agents always carry the attribute (set to None after each turn), so the dict
> lookup is production-identical, while doubles lacking the key fall through to
> the empty list. Same in-repo precedent: `_resolve_compaction_config` reads
> instance state via `__dict__` for test-double safety.

**4.6.5 Turn-end dispatch.** On the no-tool-calls exit path of
`_process_message_loop()` (anchor ~388: the `if not tool_calls:` branch, after the
`await emit(_turn_end_event(...), ...)` call — verified: `TurnEndEvent` is built via
`_turn_end_event()` helper, not inline): `await emit_turn_end_hooks(agent, content)`.
Not called on abort/timeout.

### 4.7 `src/yoker/events/types.py` + `src/yoker/events/recorder.py` —
`HOOK_APPLIED` + dataclass (§3.4)

- `events/types.py`: `HOOK_APPLIED = auto()`, the frozen `HookAppliedEvent(Event)`
  dataclass (inherits `type: EventType` — pass `type=EventType.HOOK_APPLIED` at
  construction).
- `events/recorder.py`: **`EVENT_CLASS_MAP` entry — line 44; this file is easy to
  miss** (`EventType.HOOK_APPLIED: HookAppliedEvent`). Without it,
  `deserialize_event` round-trips fail.

### 4.8 `src/yoker/ui/*` — display

- `ui/bridge.py`: after the ContextOverflow dispatch (anchor ~176), add the
  `output_hook_applied` dispatch — `handler = getattr(self.ui, "output_hook_applied",
  None)`, guarded exactly like the overflow one.
- `ui/handler.py`: document the optional protocol method
  `output_hook_applied(contributions: list[dict]) -> None` (the established
  docstring-block pattern, see `output_context_overflow` at ~344).
- `ui/interactive.py`: one dim line per event, e.g.
  `⟐ yoker_memory: +1 addendum (allowed), +2 ephemeral (allowed)` — with
  `skipped`/`dropped` shown when they occur. (Owner instruction: display in the
  current UI handlers.)
- `ui/batch.py`: **always-printed stderr** diagnostic (independent of `show_*`
  flags — same rationale as the compaction notice: it alters what the model sees).

### 4.9 Approval wiring — CLI/Session (resolved: zero new wiring)

**Resolved on-site (2026-12-06):** the existing `_approval_handler` signature —
`async (label: str, preview: str, kind: str = "file") -> bool` — carries hook
approvals unchanged. The gate calls `agent._approval_handler` with:

- `kind="hook"`
- `label`: `pipeline hook <plugin> (<lifetime>)` — e.g. `pipeline hook yoker_memory (stored)`
- `preview`: the contribution content (optionally prefixed with a
  `plugin: <name>\nlifetime: <stored|ephemeral>` summary line)

The existing chat.py wiring (`ui.confirm_approval` → Session propagation → absent in
batch) already reaches every agent — **no CLI, Session, or handler changes are
needed**; the git tool already exercises `kind="git"` through the same channel, so
`kind="hook"` rides the identical path. **Contract (pinned by tests):** interactive →
allow/skip; absent → untrusted contributions dropped. The interactive panel renders
`kind="hook"` previews sensibly (verify the panel header wording during implementation;
a `kind`-specific header string is a display-only tweak).

### 4.10 What does NOT change

- `context/` — zero changes (ephemeral never enters stored state; stored addenda enter
  through the existing `start_turn` call).
- `session/` — zero changes.
- CLI handlers — zero changes beyond (possibly) the approval wiring above.
- Trust gate mechanics for plugin loading — unchanged; injection-trust is a separate,
  additive layer (§3.3).

---

## 5. File-by-file change list & blast radius

| File | Change | LOC (est.) | Risk |
|---|---|---|---|
| `core/hooks.py` (new) | protocol, validation, gate (returns full+approved), merge, collectors | ~180 | none (new module) |
| `plugins/manifest.py` | `hooks` field | ~15 | none (additive default) |
| `plugins/loader.py` | collect `hooks` | ~10 | none |
| `plugins/__init__.py` | re-export | ~2 | none |
| `config/__init__.py` | `HooksConfig` + `PluginsConfig.hooks` | ~12 | low |
| `core/__init__.py` | Agent collection (`(source, hook)` pairs), `_turn_augmentation`, `aclose()` drain | ~40 | low |
| `core/_processing.py` | reordered seam: collect/gate/event/merge + estimate/calibration + turn-end | ~55 | **highest** — M.8 surface; protected by §6 |
| `events/types.py` | `HOOK_APPLIED` + frozen dataclass | ~30 | low (additive) |
| `events/recorder.py` | `EVENT_CLASS_MAP` entry (**easy to miss** — §4.7) | ~3 | low (round-trip test §6.7) |
| `ui/bridge.py` | `output_hook_applied` dispatch | ~12 | none |
| `ui/handler.py` | protocol documentation | ~15 | none |
| `ui/interactive.py` | render | ~30 | low |
| `ui/batch.py` | stderr diagnostic | ~25 | low |
| `cli/` + `session/` | **zero changes** (§4.9 resolved: existing `_approval_handler` + `kind="hook"`; no new wiring) | 0 | none |
| tests | `tests/test_core/test_pipeline_hooks.py` | ~450 | — |
| docs (`plugins.md`, `AGENTS.md`, `README.md`, `CHANGELOG.md`) | hooks section incl. gate + trust levels | ~80 docs | none |
| `examples/plugins/demo` | demo hooks (§7) | ~60 | none |

Total: ~410 source LOC, all additive. With no hook plugins declared: fast paths return
empty lists everywhere — byte-identical behavior (pinned by §6.1).

---

## 6. Test plan (`tests/test_core/test_pipeline_hooks.py`)

Reuse existing infrastructure (fake backends capturing submitted `messages`; fake
approval handlers; see `tests/test_core/test_tool_args_hook.py` for the pattern).

1. **Zero-overhead**: no hook plugins → submitted view byte-identical to pre-feature
   behavior; no `HookAppliedEvent`; full suite green.
2. **Wiring**: factory called once per agent with config; `None` → opt-out; raising
   factory → skipped with warning; hook count logged.
3. **Stored addendum**: contribution `{"role":"user","content":X}` (no ephemeral) →
   stored user message == raw + "\n\n" + X (raw is byte-exact prefix);
   `get_context()` contains it; session JSONL contains it after the turn; the next
   turn's submission includes it (cache-stable).
4. **Ephemeral block**: `{"ephemeral": true, ...}` → submitted view = context + block;
   stored messages and JSONL do NOT contain it; cleared after the turn.
5. **Both lifetimes combined** in one turn → both effects, in order.
6. **Approval gate**: (a) plugin in `auto_approve` → allowed, no handler call;
   (b) untrusted + fake approval handler returning True/False → allowed/skipped;
   skipped → NOT stored, NOT submitted; (c) untrusted + no handler (batch) → dropped;
   (d) gate applies to ephemeral contributions too.
7. **HookAppliedEvent**: emitted iff any contribution was produced; carries the FULL
   contribution list with per-item outcomes (allowed/skipped/dropped) — NOT the
   approved subset (gate returns `(full, approved)` per §3.1; pins the audit
   contract); all-skipped → event still fires; `serialize_event`/`deserialize_event`
   round-trip via `EVENT_CLASS_MAP` (recorder.py entry §4.7); `output_hook_applied`
   dispatched (fake UI); not emitted for observation-only hooks returning None.
8. **Validation**: `role="tool"` → contribution dropped + warning; stored contribution
   with `role="system"` → dropped; non-list return → dropped; empty list → no event.
9. **Estimate includes ephemeral** (M.8 gate): small `context.max_tokens`, large
   ephemeral block → overflow pipeline fires when context+aug exceeds cap but context
   alone does not. Stored addenda are covered via test 3 + `_estimate_tokens`
   on the merged message.
10. **Calibration purity** (M.8 capture): fake backend reporting exact
    `input_tokens`; after one turn with an ephemeral block,
    `agent._context_fixed_tokens ≈ overhead` (block NOT absorbed). Without §4.6.4 this
    test fails — it pins the invariant.
11. **Failure isolation**: `on_user_message` raising → turn completes, warning logged,
    no contribution; `close()` raising → logged, `aclose()` completes.
12. **Turn-end**: `on_turn_end` receives final content (tool-less and tool-loop turns);
    not called on abort; missing method → no error.
13. **Multi-plugin ordering**: two hook plugins → contributions concatenated in
    `config.plugins.packages` declaration order; gate evaluates each by its own plugin.
14. **Session propagation**: spawned agents get their own hook instances; approval
    handler (when wired) propagates; `aclose()` drains every agent's hooks.

Run `make check` (allow ≥300 s) and `make test-all` (3.11–3.14) before pushing.

---

## 7. Demo plugin (SDK example)

Extend `examples/plugins/demo/yoker_plugin_demo`:

- `hooks.py`: two hooks —
  - `TurnCounterHook` (observation-only: logs prompts in `on_user_message`, response
    length in `on_turn_end`; demonstrates the no-contribution path and getattr guards);
  - `AddendumDemoHook`: returns a stored contribution
    `{"role": "user", "content": "<demo-addendum>...</demo-addendum>"}` and, behind a
    second flag, an ephemeral one — demonstrates both lifetimes AND the approval flow
    end-to-end (the demo is untrusted by default → the user sees the gate working).
- `DemoPluginConfig`: opt-in fields (`demo_addendum: bool = False`,
  `demo_ephemeral: bool = False`) so the factory returns `None` when disabled — the
  full factory/opt-out pattern.
- Demo README section: enabling, the gate prompt, trusting via `auto_approve`.

---

## 8. Docs to update (same PR)

- `docs/plugins.md` — "Pipeline Hooks": manifest field, factory contract, the two
  lifetimes (with the cache trade-off spelled out), the approval gate + trust levels
  (`[plugins.trusted]` vs `[plugins.hooks] auto_approve`), `HookAppliedEvent`, the
  `<system-reminder>` content convention, lifecycle (`aclose`), trust note.
- `AGENTS.md` — module map (`core/hooks.py`) + one architecture paragraph (the
  extension point, fail-safe + gated contract).
- `README.md` — plugin capabilities: tools / skills / agents / **hooks** / config.
- `CHANGELOG.md` — Unreleased (→ 0.14.0): Added — Plugin pipeline hooks (both
  lifetimes, approval-gated by default, HookAppliedEvent).

---

## 9. Risks & mitigations

| Risk | Mitigation |
|---|---|
| M.8 calibration poisoning (ephemeral invisible to estimate/capture) | §4.6.3/§4.6.4 include ephemeral in BOTH; stored addenda are automatically inside `get_context()`; pinned by tests §6.9/§6.10 |
| Approval fatigue in subagent-heavy sessions (gate prompts per untrusted injection, incl. subagent briefs) | By design (owner ruling: global hooks); trust the plugin via `[plugins.hooks] auto_approve` to silence; revisit with experience |
| Batch/unattended surprise: untrusted contributions silently dropped | Not silent: `HookAppliedEvent` (outcome "dropped") + batch stderr line; docs state the fail-safe law |
| A bad hook breaks every turn | Fail-safe dispatch everywhere (factory, collect, gate, turn-end, close): log + skip, never propagate |
| Orphaned tool-result / dangling tool_calls in contributions | Hard validation: roles user/system only, no `tool_calls`; stored additionally requires role "user" |
| Cache invalidation from ephemeral blocks | Documented trade (§2.3); plugin-chosen; yoker takes no position |
| Stored addenda grow history | They are ordinary history: compaction prunes old turns like any content; plugins design their content caps (`max_memories`) |
| Trust confusion (load-trust vs injection-trust) | Two explicit config levels (§3.3), documented in plugins.md |
| Approval-handler integration mismatch | **Resolved** (§4.9, verified on-site 2026-12-06): existing `_approval_handler` carries `kind="hook"` unchanged — zero new wiring; contract still pinned by tests (§6.6) |
| Ephemeral `system`-role blocks mishandled by backend chat templates (appended at view END, after the primary system prompt) | Documented caveat at `CONTRIBUTION_ROLES` (§3.1): plugins should prefer role `"user"` for ephemeral blocks; `system` allowed but backend behavior must be verified per target |

---

## 10. Relationship to existing host hooks (owner ruling: keep both)

`tool_args_hook`, `on_context_overflow`, and `_approval_handler` are **host-side**
extension points: public `Agent` constructor kwargs, used by embedding applications and
Satellites, propagated by `Session`, running with harness authority. PipelineHooks are
**plugin-side**: manifest-declared, plugin-trust-gated, approval-gated for input
contributions. Different trust class and different powers — notably
`on_context_overflow` returns a replacement *stored* message list (stored-state
mutation, deliberately excluded from plugin hooks). **No deprecation**; document the
distinction. Future parity stages for plugins (`on_tool_call`, an overflow variant) are
additive options, never replacements.

---

## 11. Implementation order (one PR)

1. `core/hooks.py`: protocol + validators + gate + merge (pure functions, unit-test
   first).
2. Manifest field + loader collection + `plugins/__init__` re-export.
3. `HooksConfig` (config).
4. Agent collection + `aclose` drain.
5. The `_processing.py` seam (§4.6.1–§4.6.4) + M.8 tests (§6.9/§6.10) **first**, then
   the rest of §6.
6. Turn-end dispatch (§4.6.5).
7. `HookAppliedEvent` + bridge + interactive/batch display.
8. Approval wiring (§4.9).
9. Demo hooks (§7).
10. Docs (§8), CHANGELOG.
11. `make check` + `make test-all` green → commit with trailer
    `🤖 Implemented together with Yoker`.

After this lands unreleased on master, `../yoker-memory` is built against it via an
editable path source (see `analysis/yoker-memory-plan.md` §2). The 0.14.0 release
follows the c3:release checklist once yoker-memory works end-to-end.
