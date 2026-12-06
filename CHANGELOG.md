## Unreleased

### Added
- **Plugin pipeline hooks**: plugins can observe every user message and
  inject stored addenda (merged into the message before storage) and/or
  ephemeral blocks (this-turn-only, submitted but never stored);
  contributions are approval-gated by default (allow/skip in interactive
  sessions, dropped in unattended modes) with a config opt-out
  (`[plugins.hooks] auto_approve`); a `HookAppliedEvent` records the
  full audit trail; hooks are drained via `Agent.aclose()`.

## 0.13.0 — 2026-11-23

### Changed
- **`make` tool accepts path-style targets**: target names may now contain
  `/` (e.g. `docs/html`, `build/all`) — valid GNU make targets that were
  previously rejected as "Invalid make target name". The target pattern is
  now a single shared constant, `yoker.config.MAKE_TARGET_RE` (public),
  used both by the make tool and by the `[tools.make.allowed_env_vars]` key
  validation, so the two validations cannot drift. The rejection message now
  states the allowed character set. Security surface unchanged: leading char
  must still be alphanumeric (no flag injection), shell metacharacters are
  still rejected, and the invocation remains a no-shell list-argv subprocess.
  (Reported from live use: agent could not run a slashed Makefile target.)

### Added
- **Hermetic config loading**: `get_yoker_config` gains `user` and `project`
  flags (both default `True`, matching previous behavior). With both set to
  `False` no config file is discovered — the returned `Config` holds pure
  defaults and the plugin-config bootstrap probe is skipped (no files →
  nothing to discover). Intended for hermetic test runs and containers:
  host- and repo-level `yoker.toml` files (which may declare plugins) can
  no longer leak into unrelated test sessions; the test suite now pins its
  own config state explicitly.
- **Host-side tool-argument hook**: `Agent` gains an optional
  `tool_args_hook` constructor kwarg (sync or async callable) invoked on
  every dispatched tool call with `(canonical tool name, arguments dict)`;
  return a dict to replace the arguments or `None` to keep them (in-place
  mutation also allowed). It runs after tool-spec resolution and BEFORE
  coercion/tilde-expansion, so hook-injected values receive the same
  normalizing treatment as model-provided ones and guardrails validate the
  final values. Fail-safe by design: a missing, raising or invalid-return
  hook never breaks a tool call — the original arguments pass through with
  a warning. `Session` propagates `session._tool_args_hook` to spawned
  agents, and the `agent()` / `session()` facades accept the kwarg. Same
  pattern as the existing `_approval_handler` /
  `on_context_overflow` extension points.
  (Tests: `tests/test_core/test_tool_args_hook.py`.)
- **Harness-provided bindings channel**: embedding code (the harness) can
  feed live operating-context resources (e.g. a provider session) to the
  tools an agent executes, without per-agent tool re-registration — the
  provider module owns the key, the harness only passes the object. New
  `Binding` frozen key/value protocol in `yoker.tools.context` (key owned
  by the defining module; named Binding, not ContextVar, to avoid the
  stdlib collision), `ToolContext.bindings` field with `ctx.get(ref)`
  lookup accepting a `Binding` object or key string. `Agent` gains a
  `context_vars` constructor kwarg plus chainable `bind()` (duplicate-key
  guard, mirrors `ToolRegistry`); `Session(context_vars=...)` merges and
  propagates bindings to spawned agents (copy-not-reference, late binds
  take effect via a fresh copy per `ToolContext`); `context_vars` kwarg on
  the `agent()` / `session()` facades.
  (Tests: `tests/test_tools/test_context_bindings.py`.)
- **Turn abort (Esc+Esc)**: in the interactive CLI, pressing `Esc` twice
  within ~0.6 s while a turn is running aborts the turn cleanly — the agent
  stays alive and the session returns to the prompt with a dim
  `■ Turn aborted.` notice; no Ctrl+C + session-resume dance needed. When
  the LLM stream is in flight the partial streaming output is discarded;
  when a tool is executing, the running tool finishes and its result is
  kept while the remaining tool calls of the batch are recorded as aborted
  (`■ Turn aborted — the running tool finished; no further LLM call.`).
  `Ctrl+C` while a turn is running requests the same clean abort and the
  process exits after teardown; a second press force-exits immediately
  (`Ctrl+C` at the idle prompt behaves as before). New public API surface:
  `Agent.abort() -> bool` (False when idle; idempotent, safe from signal
  handlers), `Session.abort_foreground()` (aborts the deepest in-flight
  agent; a sub-agent abort unwinds the parent turn), exception
  `yoker.TurnAbortedError` and event `yoker.TurnAbortedEvent` (phase
  `"streaming"` | `"tools"`, reason `"user"`).
- **Websearch output-size protection (T7 pattern)**: the `yoker:websearch`
  result is now budgeted — every result's snippet is capped at 500 chars
  with a visible `… (+N chars truncated — use webfetch on the URL for
  full content)` marker, and the total serialized result is capped by the
  new `tools.websearch.max_output_kb` knob (default 50KB, same value
  backs the central `_enforce_output_limit` backstop already used for
  make/github/search). When the budget is hit, result inclusion stops
  early, `truncated` + `total_hits` are set and a remedy hint names the
  options (fewer results, more specific query, webfetch a URL). Field
  evidence: Ollama web_search returns full-page text as the per-result
  "snippet" (300KB+ per hit; a research session accumulated 9M chars
  across a handful of searches, triggering repeated context compaction).
- **Search output-size protection (T7)**: the `yoker:search` result is now
  budgeted — every rendered content/context line is capped at 500 chars
  with a visible `… (+N chars truncated)` marker, and the total serialized
  result is capped by the new `tools.search.max_output_kb` knob
  (default 50KB, same value backs the central `_enforce_output_limit`
  backstop already used for make/github). When the budget is hit the scan
  stops early, `truncated` is set and a remedy hint names the narrowing
  options (specific pattern, fewer results/context, `count_only`). This
  closes the hole where a single giant line (minified JS, data URIs)
  produced a 352K-char result consuming the context.
- **Calling-agent identity in `ToolContext`**: tools can now identify
  their caller — `ctx.agent` (new `AgentInfo` frozen dataclass,
  re-exported from `yoker.tools`) carries `id` (the session-assigned
  runtime id, the same LLM-facing string reference used by
  `send_message`; standalone agents fall back to their definition name)
  and `definition` (the agent definition name, e.g. `c3:researcher`).
  Populated by the tool executor from the live Agent; strings only, so
  the Agent/ToolContext stays Session-agnostic (`ctx.session` remains
  `None` — session-aware tools keep their closure capture).

### Run statistics (telemetry + stats tool + run lifecycle): the
  harness now records and reports per-agent run statistics. The
  `~/.yoker/usage.jsonl` log becomes the harness telemetry log: every
  record gains `agent_id` + `parent_agent_id` (session-assigned
  identity, spawn-tree linkage for per-agent attribution) and a `kind`
  (`llm_call`, `tool_call`, `turn`, `spawn`, `release`, `compaction`,
  `error`) — tool calls with success/duration/I-O bytes, turn wall-clock
  (no tokens — every token is counted exactly once on `llm_call` rows),
  spawn/release lifecycle, compaction runs and operational errors
  (idle-watchdog timeouts, retry-limit escalations). New
  Session-injected `yoker:stats` tool (scopes `self` / `subtree` /
  `session`, optional ISO `since` watermark for delta mode): per-scope
  turn/token/tool/error counts, compaction dropped-message rollup and —
  on `session` scope — spawn/release counts and peak agent concurrency.
  Spawn-tree resolution is session-scoped and watermark-immune (a
  released child still counts). Every `Session` context now writes a
  `run_start`/`run_end` bracket to the log (pid, outcome
  completed/error, run duration, agents-active-at-exit): a `run_start`
  without a matching `run_end` means the process crashed — the basis
  for run accounting and crash detection.
- **Context-log append timestamps (bug fix)**: context JSONL records
  used to carry the *file rewrite* time — every line in a resumed
  session showed the same last-save timestamp. Records now carry their
  true append time: adders stamp items at creation
  (`_appended_at`), `Persisted` uses that stamp as the record
  timestamp (fallback: rewrite time), and `load()` restores stamps so
  rewrites keep original times across resumes. Consequence: a bare
  resume (load + save, no new messages) no longer bumps a session's
  "last activity" — `list_sessions` / `--resume last` sort by real
  conversation activity. (Bug report + owner decisions from the carter
  session, feedback-carter.md.)
- **Generic tool-result preview on success lines**: a successful tool
  call now renders a compact preview of its result string under the
  ``✓ Success (N chars)`` line — default: first 3 lines via the shared
  middle-collapse convention, and every shown line capped at the
  existing ``arg_preview_head + arg_preview_tail`` budget (long
  single-line results like dict reprs collapse to ``head…tail`` instead
  of dumping the whole string) — read-style tools whose result went to
  the model only were invisible to the owner before. Preview is
  Rich-escaped, respects ``show_tool_calls`` and the new
  ``[content] tool_result_preview_lines`` setting (0 disables).
  Suppressed when the tool also emits rich owner-facing content
  (``ToolContentEvent`` via ``ToolResult.content_metadata``): the new
  ``ToolResultEvent.has_content`` flag (set at the emit branch in the
  core, no lookahead needed) tells handlers to skip the preview so a
  call is never rendered twice. Failure results keep rendering fully.
  (Proposal + owner decisions from the basset session,
  feedback-basset.md.)
- **Configurable compaction pipeline**: context overflow now runs a stage
  pipeline before dropping messages — `prune_tool_results` stubs old large
  tool-result bodies, `prune_thinking` flags old reasoning payloads,
  `force_stub_tool_results` age-blind stubs any remaining oversized tool
  result, and `cutoff` (backstop) drops the oldest non-setup messages,
  stopping as soon as the estimate is under `max_tokens * context.compact_ratio`.
  Stages and thresholds are configured via the new `[context.compaction]`
  TOML section (`strategies` order + per-stage params; TOML-only, no CLI
  flags; empty `strategies` disables compaction). Cutoff protects setup
  windows (`protect_first_user`, `protect_last_user`,
  `protect_last_assistant`, `protect_last_tool_calls`, each default 1)
  and clamps its target to a floor (`floor_tokens`, default 10% of
  `max_tokens` — `target_clamped` reports it). Fully-flagged (no-op) runs
  emit no event. The overflow event and compaction panel now report
  per-stage impact (messages flagged + tokens saved) and the truthful
  achieved token estimate; stored history (JSONL) keeps everything,
  including thinking. Each compaction run is recorded in the session JSONL
  as a `compaction` record (run id, per-stage impact, achieved estimate)
  and every pruned flag carries the originating run id — inspect it with
  `python scripts/context_report.py <session.jsonl> [--json]`.
- **Image file reading for vision models**: `read` on an image file
  (png/jpg/jpeg/gif/webp/bmp) attaches the file as a path reference on
  the role=tool message — the Ollama backend serializes it to base64 at
  submission time, so session persistence stays lean (only the path is
  stored); `offset`/`limit` are rejected for images, the file-size
  guardrail still applies, and the litellm backend strips the `images`
  key to keep cross-backend session resumption safe. Image refs are
  sent **once**: context assembly drops refs from tool messages that
  predate the most recent assistant message, so long conversations stop
  re-sending the base64 payload every turn — a stateless, retry-safe
  and resume-safe rule; harness instructions state the send-once
  contract.
- **`--resume last`**: `yoker chat --resume last` resumes the most
  recently active session.
- **Plugin tool config bootstrap (TODO 7.2)**: plugins declare a typed
  `config_class` in their manifest; a bootstrap probe discovers them
  via Clevis and augments the config schema with one field per plugin
  before the single normal config load. Plugin tools receive the
  plugin's top-level config instance as `ctx.config`
  (`config.tools.<plugin>.<tool>`), with `enabled` gating via the
  `ToolConfig` base class; the demo plugin ships an example.
- **Schema-aware per-value argument coercion at dispatch**: degraded
  argument shapes emitted by models (GLM via Ollama — stringified
  scalars like `{"limit": "100"}`, JSON-stringified objects) are
  coerced to the declared schema type at the single dispatch choke
  point, while legitimate JSON-string payloads (e.g.
  `write(content='{"key": "value"}')`) pass through verbatim — fixing
  the blunt Ollama workaround that mangled such content into a dict
  ("Invalid content parameter").
- **`update` anchor-duplication guard, EOF termination, better hints**:
  ambiguous (repeated) anchors are rejected loudly with match line
  numbers, an explicit escape hatch (`allow_duplicate_anchor`) covers
  intentional duplication, and inserts terminate cleanly at EOF.
- **Weekday in the system prompt date**: e.g. "Thursday, 2026-09-10",
  so agents know the day of week.
- **Primary agent as a real definition file**: the default primary
  agent is now loaded from `yoker/agents/definitions/primary.md` inside
  the package (registered as `yoker:primary`) instead of a synthetic
  `AgentDefinition()` with a hardcoded prompt — the primary/default
  agent can now be fine-tuned like any other agent definition, and a
  user/config/plugin definition named `primary` overrides the built-in.
- **Agent-feedback triage improvements (feedback.md, 2026-09-12 report)**:
  - **No-shell reminder names the make execution path**: the injected
    "no shell access" instruction now explicitly points to the
    Makefile/`make` tool as the execution environment for anything the
    project's targets encode — while stating the Makefile is NOT an
    escape hatch for arbitrary shell execution (no smuggling shell into
    targets, no treating missing targets as license for custom commands).
  - **`make` result leads with the verdict** (`verdict` +
    `outcome` fields, plus `passed_leg`/`failed_leg` on failure) so
    exit-0 is never misread as an error under stderr bookkeeping noise.
    These short fields are exempt from `post_filter`, so the pass/fail
    verdict survives even an aggressive error-oriented filter.
  - **`update`/`write` distinguish a true no-op from "applied but
    identical"**: `update` with `old_string == new_string` reports
    "No-op: old_string equals new_string — nothing changed" (diagnosis
    likely wrong); an edit/write that resolves to identical bytes reports
    "(applied, but file content is identical — verify this is intended)"
    instead of the ambiguous "(no content change)".
  - **Content-search binary floor**: `search` (content mode) skips
    binary junk — cache dirs (`.mypy_cache`, `.venv`, `node_modules`,
    ...) and binary extensions (`.db`, `.pyc`, `.so`, images, archives)
    — even with `include_ignored=True`, which once dragged ~14
    `.mypy_cache/**/*.db` junk "matches" into results hiding 2 real
    ones. `include_binaries=True` is the explicit opt-in; filename
    search and single-file targets are never affected. Floor
    suppressions are counted and reported in `hidden_by_ignore`, and
    the zero-result hint names the right remedy (`include_binaries` vs
    `include_ignored`).

### Changed
- **Drop Python 3.10, add 3.13 and 3.14**: `requires-python` is now
  `>=3.11`; supported floor is 3.11, CI matrix and tox run
  3.11/3.12/3.13/3.14. Falling 3.10 also unlocks modernizations:
  `asyncio.TimeoutError` → builtin `TimeoutError`,
  `datetime.timezone.utc` → `datetime.UTC`, `GuardType` →
  `enum.StrEnum` (all equivalent here — verified against every
  consumer), and the version-guarded `tomllib` test shim collapses to a
  plain stdlib re-export (the `tomli` backport dev-dependency is gone).
- **`read` offset error states 1-indexed numbering**: the out-of-range
  error now explicitly states that line numbers are 1-indexed and that
  1 is the first line — agents repeatedly misread the old message as
  0-based and burned a call on it.

### Removed
- **Dead `permissions.network_access` config field**: never enforced by
  any tool, guardrail, or setup code — its only runtime effect was
  rendering a false reminder that made spawned researchers wrongly
  conclude they had no web access and refuse research work.
- **`update` tool flexible (whitespace-normalized) matching**: the
  `require_exact_match` tool parameter and the
  `tools.update.require_exact_match` config field are gone; matching is
  now always byte-exact and unique-occurrence. Root cause: flexible
  matching could absorb the *preceding* line's terminator as leading
  whitespace when the needle's first line was indented, fusing two lines,
  corrupting the file, and reporting success (reproduced live; see the
  update-tool investigation). Anything "close but not exact" now refuses
  with the closest real line as feedback instead of applying.
  Configs setting the removed field hard-fail.

### Fixed
- **Tool descriptions cut at the first physical docstring line**: registration
  (`yoker.tools.schema._resolve_description`) took the docstring's first
  physical line, so tools whose summary sentence wrapped onto a second line
  were registered with a mid-sentence description — losing e.g. behavioral
  contracts stated after the wrap. The description is now the docstring's
  **first paragraph**: lines up to the first blank line or Google-style
  section header (`Args:`/`Returns:`/…), joined with single spaces.
  Google-style docstrings that put nothing after the summary are unaffected;
  explicit `__yoker_description__` still takes precedence.
- **Ollama backend ignored `backend.ollama.parameters`**: the
  `OllamaParameters` config (`temperature`, `top_p`, `top_k`, `num_ctx`,
  `num_predict`, `repeat_penalty`, `seed`) was parsed, validated and
  documented (`examples/yoker.toml`) but never forwarded to the Ollama
  client — a configured temperature silently had no effect.
  `chat_stream` now flattens the parameters into the request's
  `options` mapping (fields map 1:1 onto `ollama.Options`, `None`
  entries filtered; empty config ≙ no options), mirroring the litellm
  backend's parameter flattening.
- **Path guardrails never matched on Windows**: glob denylists
  (`blocked_paths`, `blocked_write_paths`) compiled to regexes that
  only understand `/`, while the absolute-path matching candidate kept
  platform separators (`str(resolved)` → backslashes on Windows), so
  every protected-name pattern (`**/Makefile`, `**/.git`, `.env.*`, …)
  silently failed to match — write/update to any protected file was
  ALLOWED on Windows, and search/list traversal checks too. POSIX was
  unmasked only via the abs-candidate ancestor accident. Two fixes:
  absolute candidates are now POSIX-normalized (`Path.as_posix()`),
  and `**/`/`/**/` compile to *zero-or-more* segments
  (`(?:.*/)?`) — `**/Makefile` now matches a root-level `Makefile` by
  construction instead of by accident; bare `**` keeps legacy
  anything-matching; trailing `/**` still requires content below the
  directory. Pinned by a new `TestGlobToRegexSemantics` unit class.
  (Surfaced by Windows CI after extending the matrix to 3.13/3.14;
  the failure set predates that commit — Windows CI had been red since
  2026-09-26.)
- **Rich markup injection via filenames in tool-content display**: a
  filename containing square brackets (e.g. `report[red].txt`) was
  interpolated unescaped into the `_show_summary`, `_show_full_content`
  and `_show_diff_content` header lines, so Rich interpreted it as a
  style tag (swallowed or restyled output). Filenames are now escaped
  via a shared `escape_rich_markup` helper (`ui/formatting.py`)
  delegating to Rich's canonical `rich.markup.escape` — which also
  removes a spurious trailing backslash the previous inline escaping
  produced on `]` characters (Rich only treats `\[` as an escape).
  Also replaces the inline escaping in `output_prompt` and the
  content-line loops. (Found by the basset session,
  feedback-basset.md.)
- **Compaction panel contradicted itself on dropped messages**: the
  headline's "Dropped N message(s)" counted ONLY the `cutoff` stage
  (``dropped_count``'s stored-based semantics), while the per-stage
  `total:` line summed all stages — e.g. "Dropped 0 message(s)" directly
  above "total: −122 msg". With stage data present, both handlers now
  headline the all-stage total with a verb that doesn't imply deletion
  ("Trimmed N message(s)", since prune/stub stages flag/stub rather than
  remove) and mark the remain figure as stored-based; legacy events
  (no stages) keep the old "Dropped" rendering.
- **Guardrail denylist depth bypass**: the default `blocked_write_paths`
  and `blocked_paths` entries used bare patterns (`Makefile`, `.git`,
  `.env`, ...) which only match at the top level of an allowed root — an
  agent could write `<allowed-root>/scratch/Makefile`, `scratch/.env` or
  reach a nested `.git` (submodule, vendored repo) without triggering the
  denylist. All security-sensitive defaults now use the `**/` prefix
  (`**/Makefile`, `**/.git`, `**/.env`, ...) so they are protected at any
  depth. Bare patterns (no slash) keep their documented root-only
  semantics for owner conventions (`local` stays root-only; the owner's
  `context` convention was removed from the list after the folder was
  merged into `local`). Interactive approval (`skip_blocks`) is unchanged;
  batch/sub-agent mode remains fail-safe HARD. Tests: new nested-path
  regression suite (incident shape `<root>/scratch-hq-runner/Makefile`),
  every default-denylist case now exercised at nested depth.
- **Bare-generic tool annotations destroyed parameter typing**:
  `Annotated`-stripping matched any `get_args()` result, so a bare
  generic (`dict[str, str] | None`) collapsed to `str` and its schema
  declared the wrong JSON type (`make.env_vars` → `"string"`). The
  strip is now gated on `__metadata__`; parameter typing derives from
  the real type (`env_vars` → `"object"`, `write.content` →
  `"string"`). Root cause of the tool-parameter schema bug chain.
- **`write`/`update` type-mismatch errors are self-correcting**: the
  error names the actual runtime type and the remedy instead of a
  generic message that caused blind retry loops.
- **Leading `~` in path-guarded tool arguments is expanded before the
  guardrails**: `~/...` paths previously stayed relative, so
  `search`/`read`/`list` failed with "Path not found" and `existence`
  silently returned `exists=False` for real files. Expansion happens
  before the approval hook and guardrails, so the `filesystem_paths`
  allowlist validates the real post-expansion path and `~/..` escapes
  are caught.
- **Session-injected tools respect `tools:` grants**: `agent`,
  `send_message` and `release_agent` were registered after the
  definition filter ran, so every session agent saw them regardless of
  its declared grants — breaking least-privilege. The filter is
  re-applied after injection (default: all-granted; explicit grants
  must list the tools; `tools: []` agents get none).
- **Session listing reports the bare session id and sorts by last
  activity**: `list_sessions()` previously reported the JSONL file stem
  (the combined `{session_id}-{agent_id}` id for per-agent files) and
  sorted by start time rather than recency.

## 0.12.0 — 2026-09-04

### Added
- **`label_create` GitHub operation**: create repository labels
  (`label`, optional `color` as 6-char hex and `description`) — the
  missing companion to `issue_edit add_label`, since gh never
  auto-creates labels. Requires explicit opt-in via
  `tools.github.allowed_operations`.
- **`issue_edit` GitHub operation**: edit existing issues — labels and
  assignees (add/remove), plus state changes (`state="closed"` closes via
  `gh issue close`, `state="open"` reopens via `gh issue reopen`).
  Returns the updated issue summary. Requires explicit opt-in via
  `tools.github.allowed_operations`, like all write operations.
- **`issue_comment` GitHub operation**: comment on an existing issue —
  required `number` and `body`, optional `repo`; returns the comment
  URL. Requires explicit opt-in via
  `tools.github.allowed_operations`, like all write operations.
- **Token usage tracking**: every LLM API call appends a JSONL record
  (timestamp, session, model, agent, input/output tokens, duration) —
  one per call, not per turn, so tool-loop iterations and sub-agents
  are counted — atomically to `~/.yoker/usage.jsonl` (`[usage]`
  config, enabled by default, disabled under pytest). `make usage`
  aggregates the log into per-model token totals and cost against a
  captured Ollama pricing table, with a client-side thinking-token
  estimate and text/JSON output.
- **Effective-configuration summary**: the environment reminder now
  embeds a curated, redacted snapshot of the effective (merged)
  configuration — github/make/git permission grants, filesystem paths,
  write-protection, backend + model, trusted plugins — so agents see
  config effects instead of discovering them via surprising tool
  rejections. Redaction is structural: credential fields are never
  read.
- **`update` tool anchor-based insert (#65)**: new `anchor` +
  `position` (`after`/`before`) parameters insert content relative to
  a unique anchor, eliminating the "Search text not found" failure
  class for inserts. Ambiguous anchors (multiple exact or fuzzy
  matches) are rejected with their match line numbers; an explicit
  anchor overrides `line_number`. Resolves #63's ambiguous-anchor rule
  by design.
- **Retry-limit escalation**: consecutive failed tool calls are
  counted (reset on every success); after
  `agent.max_consecutive_tool_failures` (default 3, `0` disables) a
  one-time system-side note is injected telling the model to stop
  retrying the same approach and to reconsider strategy or ask the
  user.

### Changed
- **github tool (#1): `repo` optional for all write operations** —
  `pr_create`, `release_create`, `issue_create`, and `label_create` no
  longer reject a missing `repo`; like the read operations, gh then
  auto-detects the repository from the current git remote, matching the
  documented "If omitted, uses current git repo" behavior. `pr_reviews`,
  `pr_comments`, and `pr_draft` still require `repo` (they use `gh api`,
  which has no auto-detection). The `require_explicit_repo` config option
  still forces an explicit repo for every operation.
- **write tool `create_parents` defaults to True**: writing to a path whose
  parent directories do not exist now creates them automatically
  (`mkdir -p` semantics) instead of failing with "Parent directory does not
  exist" — eliminating a guaranteed error → mkdir → retry round trip.
  Pass `create_parents=false` to keep the old strict behavior. The
  protected-files guardrail is unaffected: parent creation happens only
  for already-approved paths.
- **Agent boundary awareness**: the `agent` (spawn) tool descriptions now
  state that spawned agents start with a FRESH context — project context
  files and system prompt are pre-loaded, but there is no conversation
  history, so prompts must be fully self-contained — and that persistent
  agents (`ephemeral=False`) occupy a session slot until `release_agent`.
  The environment reminder opens with an explicit no-shell instruction
  (no Bash tool; stop and tell the user instead of improvising) and a
  stop-and-ask directive when blocked.
- **github CI verdict**: `pr_list`/`pr_view` compact verdicts now count
  StatusContext checks (classic commit statuses such as coverage, which
  carry `state` instead of `conclusion`) — fully green PRs no longer
  report as permanently pending.
- **UI stats line**: token count split into prompt/evaluation
  ("50/100 tokens").
- **`update`/`write` tools (#62): results include a diff of the applied
  change** — a stat line (+N −M) plus a unified diff (60-line cap, stat
  always preserved) lets the caller validate the edit without a
  read-after-write round trip and makes silent failures audible. New
  files report stat-only; overwrites diff against the previous content.
- **Descriptive invalid-argument errors**: tool calls failing on wrong
  or missing arguments now state what was wrong and list the full set
  of expected arguments (schema-driven), so the model can self-correct
  on the next attempt instead of blind-retrying; JSON-parse failures
  get the same hint.
- **Generic approval prompts with tool-provided providers**: the
  protected-path approval prompt no longer fabricates diffs for tools
  without a dedicated core branch — the nonsense
  "-[git] Makefile +[git] Makefile (approved)" preview for read-only git
  operations on write-protected files is gone. Tools can provide an
  approval-prompt builder via `__yoker_approval__` (discovered into
  `ToolSpec.approval_prompt`); core's flow is fully generic and falls
  back to an honest default (tool name + protected path + what approval
  means). git, write, update and file providers moved into their own
  modules; previews for write/update/file are byte-identical, git names
  the actual operation ("git diff"). Backward compatible: provider-less
  tools (mkdir, make, custom plugins) get the generic default
  automatically.

### Removed
- **`session.default_isolation_policy` config field**: declared and
  validated (`fresh`/`fork`) but fork was never implemented — the spawn
  path always builds a fresh context manager. A knob that silently does
  nothing is worse than no knob.

### Fixed
- **list/search tools (#61): silent ignore-rule suppression made visible** —
  a bare "0 entries"/"no matches" read as absence, misleading the agent
  into wrong conclusions or repeated searches. `list` now appends
  "N entries hidden by ignore rules (use include_ignored=true to show
  them)" and reports `hidden_entries` in metadata; `search` returns
  `hidden_by_ignore` and, when zero matches coincide with suppressed
  entries, an explicit `hint` to retry with `include_ignored=true`.
  Blocked-path suppression is not counted (separate enforcement mechanism).
- **Bare-name tool dispatch**: a model emitting a bare tool name (`list`)
  instead of the namespaced schema name (`yoker__list`) no longer fails
  with `Error: Unknown tool`. Dispatch now falls back to
  `ToolRegistry.resolve()` (precedent: `AgentRegistry.resolve()`): one
  match is dispatched, several raise an ambiguity error listing the full
  namespaced names, and the not-found error now lists the available tools
  so the model can self-correct on the next attempt.
- **make tool (#59)**: env-var rejections now name the target's effective
  allowlist (or that no entry exists — deny by default) and point to
  `[tools.make.allowed_env_vars]` in yoker.toml; the tool description now
  documents the per-target env-var mechanism.
- **post_filter guidance (#60)**: overflow guidance and the auto-injected
  `post_filter` description now include pytest collection-error patterns
  (`ERROR collecting`, `ERRORS`, `##[error]`), warn that matching is
  substring-based, explain the line-number prefix on sliced read output
  for ^-anchored patterns, and add a hint when a filter matches zero lines.
- **github tool (#68)**: allowlist rejections now name the enabling key —
  add the operation to `[tools.github] allowed_operations` in yoker.toml.
  Write operations remain opt-in.
- **update tool: operation inference corrupting files (`line_range`)** —
  the `line_range` + `new_string` → replace inference rule sat after the
  append rule, so line-based replaces were silently appended at end of
  file. Fixed by checking `line_range` first; when an operation is
  inferred, the result now names it and advises an explicit `operation`
  next time.
- **git tool: credential redaction swallowed multiple lines** — the
  redaction regex could match across a line boundary, replacing a
  multi-line span (URL + a later `:`/`@` from unrelated output) with a
  single `<redacted>` marker in `git diff`/`show` output. Matching is now
  confined to a single line; real credential URLs still redact.
- **ollama backend: stringified nested tool-call arguments** — models
  (e.g. GLM via Ollama) may send nested object/array parameter values as
  JSON strings (`{"TEST": "foo"}` arriving as `'{"TEST": "foo"}'`), which
  failed tool binding ("must be an object" for real objects). The backend
  now coerces known degraded argument shapes at the adapter boundary
  (string parsing, envelope unwrapping, one-level string-value parsing).
- **skill injection (#71)**: the invocation block no longer tells agents
  to read skill files from the filesystem ("Base directory for this
  skill:"); it now points to the `skill` tool's `resource` argument for
  loading bundled reference files.

## 0.11.0 (2026-08-31)

### Added
- **Team-of-agents operations**: `Session` now supports ephemeral agent
  spawning plus a `release_agent` tool, so agents can scale their team
  on demand and free slots when done.
- **GitHub tool expansion**: new `pr_comment`, `pr_edit` (assignees,
  reviewers, labels), `pr_draft`, `pr_ready` (draft → ready), and
  `issue_create` operations, plus draft support for `pr_create` and
  merged review comment types.
- **Git tool expansion**: new `rebase` operation, `ref` argument for
  `log`/`diff`/`show` (branch and range diffs), a `set_upstream` flag on
  `push`, and improved path error reporting.
- **Path guardrail redesign**: read/write split with spec-driven guard
  lookup and unified approval across all agents; approval prompts now
  only trigger for write/update/file tools, and read `allowed_extensions`
  supports filenames (defaults to allow-all).
- **`update` tool operation inference**: the operation is inferred from
  the arguments, while `delete` must always be requested explicitly.
- **`notify` tool**: macOS notifications for long-running tasks.
- **`/session` command**: lists active agents in the interactive UI,
  with agent names shown (in color) in feedback and stats lines.
- **`--prompt` option**: `yoker chat` now accepts a prompt argument.
- **Configurable context files**: the hardcoded `AGENTS.md` context file
  is replaced by a configurable context files list.
- **Today's date** is injected into the agent's environment information.

### Fixed
- **GitHub**: `repo_view` passes the repo positionally again, list
  operations control payload size, and `pr_comment` places the `--body`
  flag correctly before `--`.
- **Session**: sub-agent timeouts exclude approval-wait time, and spawned
  agents stay active for follow-up messages.
- **Core**: orphaned `_process_consumer` tasks no longer emit
  "Task destroyed" warnings.
- **Guardrails**: `~` is expanded in `filesystem_paths`, the allowed
  scope is checked before prompting for approval, and extension checks
  are skipped when the user approved a protected file.
- **Markdown streaming**: preserved newline between buffer and
  accumulator on flush.
- **UI**: stats line uses a consistent BULLET prefix.
- **Windows**: tilde-expansion tests set `USERPROFILE`; content-type
  detection no longer hangs.
- **Config**: read `allowed_extensions` defaults to empty (allow all).

### Changed
- **Liveness management** moved from `Session` to the `Agent` layer.
- **Makefile**: `upload` target split from `publish` for granular PyPI
  uploads.

## 0.10.1 (2026-08-12)
### Fixed
- **Ollama cloud base URL**: Corrected the Ollama cloud API endpoint in the
  bootstrap wizard.
### Added
- **`show_prompts` parameter**: `InteractiveUIHandler` now accepts a
  `show_prompts` flag (default `True`). When disabled, user input is not
  echoed to the console. Bootstrap handlers in `chat` and `init` pass
  `show_prompts=False` so API keys and other sensitive input are not
  displayed during the wizard.

# Changelog

All notable changes to yoker are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project
adheres to [Semantic Versioning](https://semver.org/).

## 0.10.0 (2026-09-16)

### Added

- **Config `enabled` master switch**: New `enabled` field on `Config` acts as
  a global on/off switch for the agent system. When set to `false`, the agent
  short-circuits without making any backend calls, useful for feature
  flagging and testing.

- **Markdown streaming with timestamps and MotD**: The interactive UI now
  supports markdown streaming with live rendering, conversation timestamps,
  and a configurable Message of the Day (MotD) banner displayed on startup.

- **Gitignore-aware search and list**: The `search` and `list` tools now
  respect `.gitignore` patterns by default, preventing noisy results from
  build artifacts, virtual environments, and other ignored paths.

- **Sleep tool**: New `sleep` tool allows agents to pause execution for
  1–300 seconds, enabling polling workflows and wait-for-state patterns.

- **Git tag creation**: The `git` tool now supports creating annotated tags
  (`tag create`) and pushing tags to remote, completing the tag lifecycle
  alongside the existing `tag list` and `tag last` operations.

- **`make verify-wheel` target**: New Makefile target to verify built wheel
  contents before publishing, complementing the existing `build` target.

- **Unified tool output formatting**: Tool call results now render with
  middle-collapse previews — long outputs are truncated in the middle with
  a `…` marker, keeping both the head and tail visible.

- **Show spinners flag**: `InteractiveUIHandler` now accepts a
  `show_spinners` flag to suppress spinner animations, useful for session
  recording and demo generation.

### Fixed

- **Malformed JSON in tool call arguments**: The agent processing loop now
  detects and repairs malformed JSON in tool call arguments (e.g., unescaped
  quotes, trailing commas) and returns descriptive error messages instead
  of crashing the tool execution loop.

- **Post-filter error preservation**: Short error messages are no longer
  stripped by `post_filter` — the filter now preserves the error field while
  still truncating oversized output.

- **Bootstrap wizard config path**: The wizard now shows the actual config
  file path in its opening step, clarifying where the configuration will be
  written.

- **Bootstrap model list**: Updated curated Ollama models from GLM-5 to
  GLM-5.2.

- **Ollama API key**: `OLLAMA_API_KEY` is now set from the config's
  `api_key` field, enabling authenticated Ollama cloud API usage.

- **List tool `max_depth` semantics**: Changed `max_depth` semantics so
  `1` means root-only (listing just the directory's immediate contents),
  matching user expectations.

- **Session file check**: Moved the session file existence check inside the
  `Session` context manager, preventing premature file access errors.

- **GitHub release notes**: Markdown characters in release notes and PR text
  are now properly escaped, preventing CLI parsing issues.

- **Demo screenshot regeneration**: Fixed demo scripts to use `Session`
  for proper `agent`/`send_message` tool injection, route `MarkdownStreamer`
  output through the recording console, show the MotD banner, and suppress
  spinners for clean recordings.

- **Search path normalization**: Paths in search results are now normalized
  to POSIX format, and trailing whitespace in formatting output is removed.

- **Tool call display**: `post_filter` is now shown in the tool call display,
  and an inline width threshold prevents excessively wide output.

- **Multi-line argument indentation**: Stripped braces and fixed
  multi-line argument indentation in tool call rendering.

- **Markdown double styling**: Rendered output is now written via `print`
  to avoid double Rich styling on markdown content.

- **mypy compliance**: Resolved `no-any-return` warning in
  `_is_skill_discovery_block`.

### Changed

- **Documentation overhaul**: Unified tagline to "Python-first agent harness
  framework", updated all documentation for 0.10.0, cleaned up TODO.md,
  and noted the cosmetic asyncio traceback in test stderr as a known issue.

- **Demo screenshots regenerated**: All demo screenshots refreshed to
  reflect the current UI state.

## 0.9.0 (2026-08-05)

### Added

- **Ollama API usage in status line**: When using the Ollama backend with an
  API key configured, the status line now shows session and weekly usage
  percentages from the Ollama cloud API (`https://ollama.com/api/usage`).
  This requires `httpx` (already a dependency) and the `api_key` field set
  in the Ollama provider config.

- **Wall-clock elapsed time**: The status line now reports wall-clock
  elapsed time for the entire turn (stream + tool calls), measured with
  `time.monotonic()`. This replaces the backend-reported
  `total_duration_ms` which only reflected the last chunk's latency, not
  the full turn duration. The timing is provider-independent.

- **Session resume hint on shutdown**: When exiting an interactive session
  with persistence enabled, a hint is printed showing the session ID and
  the `--resume` command to continue the conversation later.

- **AGENTS.md context injection**: If an `AGENTS.md` file exists in the
  working directory, its contents are embedded directly into the system
  prompt at startup, providing project-specific instructions to the agent.

- **Dict-based agent/skill directories**: The `agents.directories` and
  `skills.directories` config fields now accept a dict mapping
  `namespace → path` (e.g., `[agents.directories]` / `c3 = "../c3/agents"`)
  in addition to the list form. The dict form gives explicit control over
  the namespace name.

- **GitHub tool enhancements**: Added `workflow_logs` operation (fetches
  failed-step logs), `pr_reviews` and `pr_comments` operations, and
  `include_comments` option on `pr_view`. Removed internal output
  truncation in favor of `post_filter` guidance.

- **Git tool enhancements**: Added `pull`, `tag` (list/last), and
  `branch show_current` operations. Git `diff` and `show` now support
  files in subdirectories.

- **Search tool accepts file paths**: The `search` tool now accepts a
  single file path (not just directories) for targeted content search
  within one file.

- **Skill lazy resource loading**: Skills can now declare resources that
  are loaded on-demand via the `skill` tool, rather than all being loaded
  at startup.

- **Bare skill name resolution**: Skills can now be referenced by their
  bare name (without namespace prefix) when there is no ambiguity.

- **File tool (copy/move/delete)**: New `file` tool for filesystem
  operations (copy, move, delete) with recursive support.

- **`make clean-sessions`**: New Makefile target to delete session `.jsonl`
  files older than a configurable age.

- **Custom Yoker badge**: Added a custom SVG badge for README
  documentation.

### Changed

- **`output_stats` signature**: The `UIHandler.output_stats` method now
  accepts an optional `usage_limits: dict[str, object] | None` parameter.
  All implementations (`InteractiveUIHandler`, `BatchUIHandler`) and
  test mocks have been updated.

- **`update` tool: `line_range` parameter**: The `replace` and `delete`
  operations now accept a `line_range` parameter (`[start, end]`, 1-indexed,
  inclusive) to edit a range of lines directly without string matching. This
  avoids ambiguous matches in large files and enables precise line-targeted
  edits. When `line_range` is provided, it takes precedence over `old_string`.

- **`update` tool: `require_exact_match` per-call override**: The
  `require_exact_match` parameter can now be passed per-call to override the
  config default. When set to `false`, whitespace is normalized for matching
  (regex-based fuzzy match), and the first occurrence is used without
  ambiguity errors.

- **`update` tool: improved error messages**: When `old_string` is not found,
  the error message now includes the closest matching line with a similarity
  percentage. When multiple matches are found, the error lists the line
  numbers of all occurrences and suggests using `line_range`.

- **`update` tool: `insert`/`append` operations**: Replaced
  `insert_before`/`insert_after` with a cleaner set: `insert` (content
  appears at `line_number`, pushing existing lines down) and `append` (add
  content at end of file, no `line_number` needed). Operations are now:
  `replace`, `insert`, `append`, `delete`.

- **Default Tools Behavior (M.2, Option C)**: Agent definitions without a
  `tools:` line now grant ALL config-enabled tools at runtime. Previously,
  a missing `tools:` field raised `ConfigurationError` at load time. To get
  "no tools", explicitly set `tools:` (bare), `tools: null`, `tools: ~`,
  `tools: ""`, or `tools: []` in YAML; or pass `tools=None` / `tools=[]` to
  `AgentDefinition()` / `yoker.agent()`. A visible WARN event
  `agent_tools_default_granted` is emitted whenever all-tools is granted by
  omission, so operators can spot agents that silently broadened on upgrade.
  The `ALL_TOOLS` sentinel is a module-level `[]` (empty list) in
  `yoker.agents.schema`, used as the default value of
  `AgentDefinition.tools`. It distinguishes "no `tools:` line" (`ALL_TOOLS` —
  all tools) from "tools explicitly empty" (`[]` — no tools) via identity
  (`is ALL_TOOLS`). The sentinel is resolved in exactly ONE place —
  `Agent._filter_tools_by_definition` — which replaces it with the real list
  of all tool names from the registry; everywhere else, `tools` is just a
  list.

- **Validator on runtime path**: `validate_agent_definition` is now called
  during `Agent` construction (warnings only; never blocks). Unknown bare
  tool names and disabled tools produce warnings instead of raising. The
  runtime `_warn_missing_tools` check stays authoritative for tool
  availability.

- **Thin API tools contract aligned with `AgentDefinition` (M.2)**: The
  `yoker.agent()` / `yoker.process()` / `yoker.do()` / `yoker.session()`
  `tools` kwarg now defaults to the `ALL_TOOLS` sentinel (all tools) and is
  passed through UNCHANGED to `AgentDefinition` — the previous api.py bridge
  that translated `tools=None` → `ALL_TOOLS` (all tools) is removed. This
  eliminates the dual contract: `yoker.agent(tools=None)` now means "no
  tools" (matching `AgentDefinition(tools=None)`), not "all tools". Omit the
  arg (or pass `ALL_TOOLS` explicitly) for all tools; `tools=[]` also
  disables all tools; `tools=["read", ...]` filters as before.

- **Builtin tool names namespaced**: Built-in tools are now prefixed with
  `yoker:` namespace (e.g., `yoker:read`, `yoker:write`) for consistency
  with agent and skill namespacing.

- **Async subprocess execution for tool calls**: Tool calls are now rendered
  immediately in the UI while subprocess execution runs asynchronously,
  improving responsiveness.

- **Post-filter improvements**: `post_filter` now applies on failure results,
  filters the `error` field, and enforces output limits after filtering.
  Tool args are no longer mutated. Content metadata content is also filtered.

- **Git flag naming**: Underscores in git flag names are now converted to
  dashes (e.g., `show_current` → `show-current`) for consistency with Git CLI
  conventions.

### Fixed

- **Config union type corruption**: Reordered `directories` field type from
  `tuple[str, ...] | dict[str, str]` to `dict[str, str] | tuple[str, ...]`
  to prevent dacite from matching TOML dicts against the tuple type first
  (which iterated dict keys character-by-character, corrupting
  `{"c3": "../c3/agents"}` into `("c", "3")`).

- **Agent process-consumer task leak**: The process-consumer task is now
  properly cancelled when an agent is released, preventing asyncio warnings.

- **Tool-execution spinner during approval**: The spinner is now stopped
  before the approval prompt is shown, preventing UI overlap.

- **Windows CI failures**: Unix-only tests are now skipped on Windows to
  fix CI. The `nul.txt` test fixture was renamed to avoid the Windows
  reserved device name.

- **GitHub workflow run IDs**: Raised `_MAX_NUMBER` to 64-bit to handle
  large GitHub Actions workflow run IDs.

- **GitHub empty array handling**: GitHub tool now handles empty arrays in
  responses and removes `--json` flag for write operations.

- **Session back-reference**: `agent._session` is now set for all agents,
  fixing the `/agents` slash command.

- **Agents allowlist default**: Agent definitions without an `agents`
  allowlist in frontmatter now default to `ALL_AGENTS` instead of raising
  an error.

### Upgrade Notes

- **Plugins with a missing `tools:` line gain all tools on upgrade.** Add an
  explicit `tools: []` to agent definition files that should have no tools.
  The bundled `examples/plugins/demo/.../backwards.md` already uses
  `tools: []` as a regression guard.

- **`update` tool: `insert_before`/`insert_after` removed.** Use `insert`
  at `line_number` (content appears at that line) or `insert` at
  `line_number + 1` to replicate `insert_after`. Use `append` to add
  content at end of file.

## 0.8.0 (2026-07-15)

### Added

- **CLI Subcommands (MBI-004)**: Seven subcommands registered with Clevis:
  `chat` (default, interactive REPL), `run`, `init`, `config`, `loop`,
  `inspect`, and `container`.
- **Config-override manifest layer**: `agent.toml` support for agentic
  packages, with deep-merge of nested table overrides and TOML array
  replacement for tuple-typed fields.
- **Two-phase source resolution**: `resolve_source()` then `load_source()`
  supports module, folder, GitHub URL, and zip file sources.
- **Security trust gate**: `check_source_allowed()` is a security invariant
  — `load_source()` is never called before the trust gate returns True.
  Non-interactive mode rejects untrusted sources by default
  (`YOKER_TRUST_SOURCE=1` env var overrides).
- **`yoker run <source>`**: Flagship command for running agentic packages,
  with `--dry-run`, `--persist`, and `--session-id` options.
- **`yoker inspect <source>`**: Read-only source report (no trust gate, no
  code execution).
- **`yoker loop <source>`**: Interval-based execution with graceful shutdown.
- **`yoker container <source>`**: Dockerfile/Containerfile generation with
  security hardening.
- **`yoker init`**: Config generation with bootstrap wizard integration.
- **`yoker config`**: Display effective configuration with API key masking.

### Changed

- **Clevis upgraded from 0.3.3 to 0.7.0**: Replaced `sys.argv` patching with
  native Clevis `default_cmd=True`; replaced private Clevis internals with
  the public 0.7.0 API (`clevis.load`, `build_default_cascade`,
  `get_config(cascade=...)`); removed all `TODO(clevis-feature-request)`
  workarounds and `type: ignore[attr-defined]` comments.
- **`dacite` added as explicit dependency**: Was previously transitive
  through Clevis.

### Fixed

- **Windows-specific test failures**: Path and permission assertions now
  pass on Windows.

## 0.7.0 (2026-07-07)

### Added

- **Python API Facade (MBI-003)**: New thin single-module public API in
  `yoker.api` exposing `process`, `do`, `agent`, `session`, `run_sync`, and
  `ThinkingLiteral`. `yoker.agent(**kwargs)` is the reusable factory
  (builder → customised `Config` → `Agent`); `yoker.process` / `yoker.do`
  are one-shot helpers built on it; `yoker.session(...)` is an async context
  manager yielding the real `yoker.session.Session`.
- **Session.send accepts Agent instances**: `Session.send(*, to, from_,
  content)` resolves `Agent` instances back to ids via `_id_of()`; the
  `agent` tool and `send_message` tool fold spawn/process/release inline.
- **Session.create_primary_agent**: Single end-to-end path for creating the
  primary agent, used by both `__main__.py` and `yoker.session()`.
- **Python API examples**: New `examples/python_api/` covering builder,
  one-shot, sync usage, sessions, event handling, skill invocation, and a
  full workflow.
- **Context Manager Factory**: `yoker.context.factory` constructs the
  context manager agent-scoped from `Config`; `Session` owns the lifecycle
  and passes the context manager into `Agent`.
- **Structured Logging at CLI Startup**: CLI wires `structlog` configuration
  at startup.

### Changed

- **Agent package relocated**: `yoker.agent` → `yoker.core` (unified `Agent`
  class backed by `_setup.py` / `_processing.py`).
- **Plugin loader merged**: `yoker.plugins.loader` consolidated;
  registries (`ToolRegistry`, `SkillRegistry`, `AgentRegistry`) now own
  their own plugin registration. `register_tools` / `register_skills` free
  functions removed.
- **API collapsed to a module**: `yoker.api` is now a single module
  (`api.py`), not a package; `_internal`/`one_shot`/`session` submodules
  removed.
- **Config dataclasses unfrozen**: `Config` and provider configs are now
  mutable, eliminating `replace()` workarounds.
- **session() signature explicit**: `yoker.session(id=..., *, persist=True,
  fresh=False, **kwargs)` uses explicit kwargs instead of a kwargs-pop block.
- **Plugins-enabled sanity check**: Moved into `Config` validation;
  `check_plugins_enabled` removed. The plugins-disabled warning is now
  visible and covers CLI `--with` packages too.
- **Clearer session error**: `Session` emits a clear error when a configured
  agent cannot be resolved.

### Removed

- **Public API removals**: `ApiSession`, `make_config`, `Message`,
  `SpawnResult`, `EventReplayAgent`, `ThinkingMode` (public re-export),
  `add_event_handler` / `remove_event_handler` / `get_event_handlers`
  (use `Agent.on_event(handler)`), `max_recursion_depth` config field,
  `load_configured_plugins`, `check_plugins_enabled`,
  `register_tools` / `register_skills` free functions,
  `yoker.plugins.registration` module, `yoker.api` submodules
  (`_internal` / `one_shot` / `session`), `yoker.events.replay`,
  `yoker.session.message`, `yoker.session.spawn_result`.

### Fixed

- **5 code regressions from MBI-003 cleanup**:
  - `Agent.__init__` coerces `plugins=None` to `()` so `load_plugins` never
    receives a non-iterable `None`.
  - `context/factory` sanitizes `agent_id` colons before filename
    interpolation so namespaced ids like `file:researcher` pass
    `validate_session_id`.
  - `Session._derive_config` deep-copies `parent_config` before applying
    model override, leaving the caller's sub-config untouched.
  - `render_config_toml` deep-copies config before applying overrides so
    `_set_dotted` no longer mutates the caller's `Config`.
  - `agents/registry` drops a stray `raise` in `register_config_agents` so
    invalid/malformed agent dirs are warned-and-skipped, not fatal.
- **CLI logging wiring**: Structured logging configured at startup.
- **Stale test mocks**: Fixed 6 stale `yoker.core.Agent` mock targets.

### Documentation

- Refreshed `CLAUDE.md` module structure to match the current tree.
- Refreshed user-facing docs: `README.md`, `docs/quickstart.md`,
  `docs/api/index.md`, `docs/rationale.md`.
- Cleaned up `PLAN.md` and `TODO.md`; added `DEVELOPMENT.md`.
- Updated `MBI-003 Python API` design doc.

## 0.6.0 (2026-07-03)

### Added

- **Multi-Provider Backend System (MBI-006)**: Introduced a `ModelBackend`
  Protocol with `ChatChunk` abstraction, plus `OllamaBackend` and
  `LitellmBackend` adapters. Yoker now supports OpenAI, Anthropic, Gemini,
  and Ollama through a unified backend layer.
- **BackendConfig Tagged Union**: New `BackendConfig` schema with
  provider-specific config classes (`OllamaConfig`, `GenericConfig`,
  `GeminiConfig`, etc.), eliminating provider-specific if-then-else chains
  in config validation.
- **API Key CLI Exclusion**: API keys are now excluded from CLI argument
  rendering to prevent accidental exposure.
- **Token Accounting**: `TurnEndEvent` now carries `input_tokens` and
  `output_tokens` for usage tracking.
- **Bootstrap Wizard (MBI-002)**: Interactive onboarding wizard with
  multi-provider support, curated model selection, ASCII art banner,
  provider display in welcome message, and step-by-step configuration flow.
- **Provider-aware Subagent Spawning**: `Agent.subagent()` now uses the
  parent's backend, keeping spawned agents provider-agnostic.
- **End-user Documentation**: New getting-started guides for Yoker, Ollama,
  and Gemini (with screenshots), plus a comprehensive models reference page.

### Fixed

- **User-Friendly LiteLLM Errors**: LiteLLM exceptions are now caught and
  surfaced as clean messages instead of stack traces.
- **Tool Calling in LitellmBackend**: Corrected tool-calling implementation
  to properly forward tool invocations across providers.
- **Litellm Logging Noise**: Suppressed INFO-level logging from LiteLLM
  across all logger names.
- **Bootstrap Security**: Bootstrap inputs are no longer logged to command
  history (prevents API key leakage in shell history).
- **GeminiConfig Initialization**: Ensured `GeminiConfig` is initialized
  when the Gemini provider is selected during bootstrap.
- **Ollama Web Tools**: Populated `Agent._tool_backends` so Ollama web tools
  work correctly.
- **Windows CI**: Skipped Unix-only assertions (chmod 600, tilde expansion,
  history security tests) on Windows CI runners.
- **Provider Error Display**: Improved error rendering for provider errors
  in the interactive UI.

### Changed

- **Provider Configs Module**: Split provider configs into a dedicated
  `providers` module; added `GenericConfig` for unknown providers.
- **Centralized DEFAULT_BASE_URLS**: Moved default base URLs from
  `LitellmBackend` into the provider config classes.
- **Skills Loading Warning**: Centralized the `skills_dir` not-found warning
  in `load_skills_from_package`.
- **Documentation Refactoring (PR #39)**: Comprehensive documentation review
  with 33 fixes, reorganized screenshots, corrected version references, and
  a new models reference page.

## 0.5.0 (2026-06-26)

### Added

- **UI Separation Migration Complete**: Agent layer is now purely
  event-driven; UI layer owns all presentation.
- **UIHandler Protocol**: Added `UIHandler` protocol with built-in
  `InteractiveUIHandler` and `BatchUIHandler`.
- **UIBridge**: Dispatches agent events to UI handlers without terminal
  logic in the agent.
- **Plugin System**: Load tools, skills, and agents from Python packages
  via `--with <package>`.
- **Plugin Manifest**: Added `__YOKER_MANIFEST__` plugin declaration format.
- **Content Type Detection**: Added content type detection utility
  (`yoker.content_type`).
- **Tool Content Events**: Tools now emit `ToolContentEvent` with
  appropriate MIME types.
- **Slash Commands**: Added `/skills`, `/context`, `/tools`, `/agents`
  commands.
- **Clevis Integration**: Migrated configuration system to Clevis with
  auto-generated CLI arguments.

### Changed

- **Agent Lifecycle**: Removed `Agent.begin_session()` and
  `Agent.end_session()`; agent lifecycle is now create → use → discard.
- **ConsoleEventHandler Removed**: All terminal output is handled by
  `UIHandler` implementations.
- **Agent Refactoring**: Refactored `Agent` into `yoker.agent` package with
  modular components.
- **ContextManager**: Now list-like and extends `UserList`.

### Fixed

- **NetworkError Handling**: Graceful handling of non-recoverable
  `NetworkError` in the CLI session loop.
- **Content Type Detection**: Fixed content type detection fallbacks for
  unknown file types.
- **Tool Parsing**: Tools are now parsed into `ToolSpec` during plugin load
  for consistent architecture.
- **SecurityError Handling**: `clevis.SecurityError` is now caught and
  displays a clean error message.
