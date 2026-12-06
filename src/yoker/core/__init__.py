"""

Asynchronous Agent implementation for Yoker.

"""

import asyncio
import inspect
import os
import time
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import TYPE_CHECKING, Any

from dotenv import load_dotenv
from structlog import get_logger

from yoker.agents import (
  ALL_TOOLS,
  AgentDefinition,
  load_agent_definition,
  load_builtin_primary_definition,
  validate_agent_definition,
)
from yoker.backends import ModelBackend, create_backend
from yoker.builtin import make_skill_tool
from yoker.config import Config, get_yoker_config
from yoker.context import ContextManager, create_context_manager
from yoker.core._processing import emit, process_message
from yoker.core._setup import create_web_guardrails
from yoker.core.thinking import ThinkingMode
from yoker.events import EventCallback, EventType, TimeoutEvent
from yoker.exceptions import ConcurrentLoopError, ConfigurationError, SkillError, TurnAbortedError
from yoker.logging import configure_logging
from yoker.plugins import load_plugins, warn_plugins_disabled
from yoker.skills import SkillRegistry, load_skills
from yoker.tools import ToolRegistry
from yoker.tools.guardrails import Guardrail
from yoker.tools.guardrails.path import ReadPathGuardrail, WritePathGuardrail
from yoker.usage.logger import log_error_usage

if TYPE_CHECKING:
  from yoker.session import Session

logger = get_logger(__name__)


class Agent:
  """Asynchronous agent that chats with model backends and uses tools."""

  _session: "Session | None" = None

  # Session-assigned runtime identity (set by Session._create_agent for
  # agents in a session; None for standalone agents). Feeds per-agent
  # attribution in the telemetry log (usage/logger.py).
  _agent_id: str | None = None
  _parent_agent_id: str | None = None

  def __init__(
    self,
    config: "Config | None" = None,
    thinking_mode: ThinkingMode = ThinkingMode.ON,
    agent_definition: AgentDefinition | None = None,
    agent_path: Path | str | None = None,
    context_manager: "ContextManager | None" = None,
    plugins: tuple[str, ...] = (),
    backend: "ModelBackend | None" = None,
    parse_cli_args: bool = False,
    console_logging: bool = True,
    tool_args_hook: "Callable[[str, dict[str, Any]], dict[str, Any] | None] | None" = None,
    context_vars: "list[Any] | None" = None,
  ) -> None:
    """Initialize the async agent.

    Args:
      config: Optional explicit config. If omitted, config is discovered via
        Clevis after loading .env / .env.local files.
      thinking_mode: Thinking mode for the model.
      agent_definition: Optional explicit agent definition. When provided,
        takes precedence over ``agent_path`` and config-based discovery.
      agent_path: Optional path to an agent definition file.
      context_manager: Optional context manager.
      plugins: Optional plugin packages to load (tools/skills only; plugin
        agent definitions are registered by the Session layer).
      backend: Optional ModelBackend instance. If not provided, one is
        created from ``config``.
      parse_cli_args: Whether to parse CLI arguments
      console_logging: Whether to enable console logging. The CLI sets this to
        False so the UI layer owns all terminal output.
      tool_args_hook: Optional host-side hook (sync or async) invoked on
        every dispatched tool call, receiving ``(canonical tool name,
        arguments dict)``. Return a dict to replace the arguments or
        ``None`` to keep them unchanged. Fail-safe: on error the tool runs
        with the original arguments. The stored attribute
        (``agent._tool_args_hook``) can also be reassigned later.
      context_vars: Optional list of :class:`yoker.tools.Binding` (or
        protocol-compatible ``.key``/``.value``) objects to bind for this
        agent's run. Values are stored keyed by ``key`` and injected into
        every :class:`ToolContext` as ``bindings`` — the harness → tools
        channel for live operating-context resources (e.g. a provider
        session). See :meth:`bind`.
    """

    # load env vars from .env files (we shouldn't have to do this, but hey 😇)
    load_dotenv(Path(".env"))
    load_dotenv(Path(".env.local"))

    # adopt config or load yoker configuration
    self.config: Config = config if config else get_yoker_config(cli=parse_cli_args)

    # master switch: refuse to run unless the user has explicitly enabled Yoker.
    # Bypassed in dev/test mode (YOKER_DEV_MODE=1 or running under pytest),
    # mirroring the security-bypass pattern in get_yoker_config.
    _dev_mode = os.environ.get("YOKER_DEV_MODE") == "1" or bool(
      os.environ.get("PYTEST_CURRENT_TEST")
    )
    if not self.config.enabled and not _dev_mode:
      raise ConfigurationError(
        "enabled",
        "true",
        "Yoker is not enabled. Set enabled = true in your config "
        "(~/.yoker.toml or ./yoker.toml) to acknowledge the risks of running "
        "an LLM-powered agent with filesystem, network, and code-execution tools.",
      )

    # with config available, configure logging (will be skipped if already done)
    configure_logging(self.config.logging, console=console_logging)
    logger.info("agent config", source="provided" if config else "loaded")

    # config sanity: plugin packages requested (config or CLI) but plugins disabled
    if not self.config.plugins.enabled and (self.config.plugins.packages or plugins):
      warn_plugins_disabled()

    # set up registries for tools and skills.
    self.tools: ToolRegistry = ToolRegistry()
    self.skills: SkillRegistry = SkillRegistry()

    # CLI-supplied plugin packages (--with), kept separate from config.plugins.packages.
    # Coerce None → () so downstream iterables always have something to extend.
    # Use `is not None` (not `or`): an empty tuple is falsy but a valid value.
    self._cli_plugins: tuple[str, ...] = plugins if plugins is not None else ()

    # skills are loaded from directories specified in config (per-agent).
    self._load_skills()

    # load tools and skills from plugins. Plugin agent definitions are
    # skipped here (no session registry); the Session layer registers them.
    loaded_plugins = list(load_plugins(self.config, self._cli_plugins))
    self.tools.register_plugin_tools(loaded_plugins, self.config)
    self.skills.register_plugin_skills(loaded_plugins)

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

    # load own definition
    self.definition: AgentDefinition = self._resolve_agent_definition(agent_definition, agent_path)

    # validate the resolved definition against config constraints (warnings
    # only; never blocks construction — the runtime _warn_missing_tools check
    # stays authoritative for tool availability).
    self._validate_definition()

    # Skill tool: registered when skills are available and the tool is enabled.
    if self.config.tools.skill.enabled and len(self.skills):
      self.tools.register(make_skill_tool(self.skills), namespace="yoker")

    # setup the model
    self.model: str = self._resolve_model()
    self.thinking_mode: ThinkingMode = thinking_mode

    # setup the backend for the model provider. When a backend is provided
    # (e.g. shared from a Session), use it; otherwise create one from config.
    if backend is not None:
      self._backend: ModelBackend | None = backend
    else:
      self._backend = create_backend(self.config)

    # prepare guardrails
    query_guardrail, url_guardrail = create_web_guardrails(self.config)
    self._guardrails: dict[str, Guardrail | None] = {
      "path_read": ReadPathGuardrail(self.config),
      "path_write": WritePathGuardrail(self.config),
      "query": query_guardrail,
      "url": url_guardrail,
    }

    # tool backends for context injection. Populated for the configured
    # provider (Ollama today) so the websearch/webfetch tools resolve to
    # OllamaWebSearchBackend / OllamaWebFetchBackend instead of failing
    # with "No backend configured".
    # Note: We extract the Ollama client from the backend for web tools.
    self._tool_backends: dict[str, Any] = self._create_tool_backends()

    # set up the context manager (config-driven via factory when not provided)
    self.context: ContextManager = (
      context_manager
      if context_manager is not None
      else create_context_manager(self.config, self.definition.name)
    )

    # back-reference triggers initial context + skill discovery block setup
    self.context.agent = self

    # Projection thinking-strip switch: backends with provider-side
    # context management (Anthropic) keep unflagged thinking in the
    # submitted view — the provider clears it server-side. All other
    # backends strip thinking at projection level (stored history keeps
    # it; see BaseContextManager.get_context).
    self.context.strip_thinking_in_view = not getattr(
      self._backend, "supports_context_management", False
    )

    self._event_handlers: list[EventCallback] = []

    # Context-size calibration for the overflow check, updated from backend
    # usage captures (see _processing._capture_calibration):
    #   _context_fixed_tokens — fixed prompt overhead in tokens (system
    #     prompt, tool schemas, definitions); None until the first capture.
    #   _context_ratio — real-tokens-per-char4 density of recently added
    #     content, learned from consecutive capture deltas.
    #   _context_char4_at_capture — char/4 snapshot at the last capture
    #     (delta-learning base).
    #   _context_last_input_tokens — last server-reported input token
    #     count, persisted across turns so every turn's first size check
    #     uses the truthful number instead of the overhead-blind heuristic.
    #   _context_submission_image_count — image refs carried by the last
    #     SUBMITTED view (send-once images serialize to base64 server-side):
    #     server input_tokens include those tokens but char4 does not, so a
    #     capture from an image-bearing request must not re-derive
    #     ``fixed`` (see _capture_usage; TODO.md M.8).
    self._context_fixed_tokens: int | None = None
    self._context_ratio: float = 1.0
    self._context_char4_at_capture: int | None = None
    self._context_last_input_tokens: int | None = None
    self._context_submission_image_count: int = 0

    # agent process queue:
    # serializes concurrent ``process()`` calls so the backend never sees
    # parallel ``chat_stream`` invocations on the same agent. Lazily
    # initialized on the first ``process()`` call, and — when the loop it
    # was created on has since been closed — rebuilt from scratch on the
    # newly running loop (sequential cross-loop reuse, e.g. one
    # ``asyncio.run(agent.process(msg))`` per turn from a sync wrapper).
    # ``_process_loop`` records the loop the current machinery is bound to;
    # it is the discriminator for the rebuild-vs-reuse decision in
    # ``process()``. Reuse from a second, still-running loop fails loud
    # with ``ConcurrentLoopError`` (no silent consumer forking).
    self._process_queue: asyncio.Queue[tuple[str, asyncio.Future[str]]] | None = None
    self._process_task: asyncio.Task[None] | None = None
    self._process_loop: asyncio.AbstractEventLoop | None = None

    # idle-timeout watchdog. The watchdog monitors the LLM streaming
    # phase only (``_consume_stream``): if the agent has not received any
    # data from the backend for ``timeout_seconds`` consecutive seconds,
    # the watchdog cancels the in-flight stream, emits a TimeoutEvent, and
    # raises TimeoutError to the process() caller.
    #
    # _last_activity is a monotonic timestamp updated by _touch_activity()
    # on every chunk received from the backend. The watchdog is started
    # before each ``_consume_stream`` call and stopped after it completes.
    # Tool execution time is NOT monitored — the agent is actively working
    # during tools, not idle.
    self._last_activity: float = time.monotonic()
    self._idle_watchdog_task: asyncio.Task[None] | None = None
    # Set by the idle watchdog before cancelling the consumer, so the
    # consumer can distinguish a timeout-induced cancellation from an
    # external cancellation (e.g. aclose). On timeout the consumer sets
    # TimeoutError on the future and goes back to waiting on the queue —
    # the agent stays alive for the next ``process()`` call.
    self._timed_out: bool = False
    # Set by :meth:`abort` when the user (or a harness) requests a stop of
    # the in-flight turn. Like ``_timed_out`` this flag lets the consumer
    # distinguish an abort-cancellation from an external cancellation and
    # resolve the future with ``TurnAbortedError`` instead of propagating
    # ``CancelledError`` — the agent stays alive for the next ``process()``
    # call. The flag is reset by the consumer once the abort is observed.
    self._abort_requested: bool = False
    # ``"streaming"`` while the LLM stream is being consumed, ``"tools"``
    # while tool calls are being executed, ``None`` between turns. Used by
    # ``abort()`` to decide whether the in-flight turn can be cancelled
    # immediately (streaming) or must let the running tool finish first.
    self._turn_phase: str | None = None

    # Protected-file / git-operation approval handler (MBI-009 T12). Optional
    # async callable wired by the CLI in interactive mode. When set, the
    # processing loop invokes it before write/update on a write-blocked file
    # (with kind="file") and the git tool invokes it for non-auto-permissioned
    # operations (with kind="git"). The WritePathGuardrail soft block is skipped
    # (interactive approval flow). When None (non-interactive / library use),
    # the soft block fires for write-blocked files and the git tool blocks.
    # Typed as a narrow callable so the Agent stays UI-agnostic.
    self._approval_handler: Callable[[str, str, str], Awaitable[bool]] | None = None

    # Host-side tool-argument hook (per-agent injection point). Optional sync
    # or async callable invoked by the processing loop (_run_tool →
    # _apply_tool_args_hook) on EVERY dispatched tool call, after the tool
    # spec is resolved and before argument normalization/guardrails. Receives
    # (canonical namespaced tool name, arguments dict); returns a replacement
    # dict or None to keep the arguments unchanged. Wire via the
    # `tool_args_hook` constructor kwarg or reassign the attribute later.
    self._tool_args_hook: Callable[[str, dict[str, Any]], dict[str, Any] | None] | None = (
      tool_args_hook
    )

    # Harness-provided operating-context bindings (key → live value), fed to
    # tools via ToolContext.bindings. Populated via the `context_vars`
    # constructor kwarg or :meth:`bind` (both validate the protocol
    # contract: objects must carry a non-None ``.key``). Late bind() calls
    # still take effect — the executor snapshots the dict fresh per call.
    self._context_vars: dict[str, Any] = {}
    if context_vars:
      self.bind(*context_vars)

    # check that all requested tools for the agent are available (warn before filtering)
    self._warn_missing_tools()

    # filter tools based on agent definition (only keep specified tools)
    self._filter_tools_by_definition()

    logger.info("agent", agent=self)
    logger.debug("agent", skills=list(self.skills.keys()))
    logger.debug("agent", tools=list(self.tools.keys()))

  def __repr__(self) -> str:
    return f"Agent({self.definition.name},tools={len(self.tools)},skills={len(self.skills)})"

  def on_event(self, handler: EventCallback) -> EventCallback:
    """Register an event handler and return it for chaining.

    Accepts a sync or async callable accepting an :class:`yoker.events.Event`
    (or a :class:`yoker.events.SessionEvent` envelope when the agent is part
    of a :class:`yoker.session.Session`).

    Args:
      handler: A callable accepting an :class:`yoker.events.Event`. May be
        sync or async.

    Returns:
      The same ``handler`` callable, so callers can chain or inline the
      registration (e.g. ``agent.on_event(print)``).
    """
    is_async = inspect.iscoroutinefunction(handler) or (
      callable(handler) and inspect.iscoroutinefunction(type(handler).__call__)
    )
    logger.info(
      "handler registered",
      handler=getattr(handler, "__name__", str(handler)),
      is_async=is_async,
    )
    self._event_handlers.append(handler)
    return handler

  def bind(self, *vars: Any) -> "Agent":
    """Bind host-provided :class:`Binding`-protocol objects to this agent.

    Each object must carry a non-None ``.key`` (the namespaced identifier
    owned by the module defining the variable) and an optional ``.value``
    (the live resource for this agent's run). Values are stored keyed by
    ``key`` and injected into every tool call's :class:`ToolContext` as
    ``bindings`` — provider tools resolve them via ``ctx.get(...)`` using
    their own key, so the harness never needs provider-specific names.

    Chaining: returns ``self``, so ``Agent(...).bind(session).process(...)``
    works. Calling ``bind`` again with the same ``key`` raises
    :class:`ValueError` (duplicate-key guard — mirrors ToolRegistry), so
    two providers colliding on a key fail loudly at bind time.

    Args:
      vars: One or more :class:`yoker.tools.Binding` objects (or any
        structurally-compatible ``.key``/``.value`` objects). Late calls
        take effect immediately — the tool executor snapshots the
        binding dict fresh on every tool call.

    Returns:
      This agent, for chaining.

    Raises:
      ValueError: When a binding lacks a ``.key`` or a key is already bound.
    """
    for var in vars:
      key = getattr(var, "key", None)
      if key is None:
        raise ValueError(
          f"Binding-like object must define a non-None '.key' (got {type(var).__name__}: {var!r})."
        )
      if key in self._context_vars:
        raise ValueError(f"Binding '{key}' is already bound (duplicate key).")
      self._context_vars[key] = getattr(var, "value", None)
      logger.info("binding_bound", key=key)
    return self

  async def do(
    self,
    skill_name: str,
    prompt: str,
    args: str = "",
  ) -> str:
    """Invoke a skill as a command on this agent and return the response.

    Loads the skill's context into the conversation (via
    :meth:`inject_skill_context`) and then runs a single
    :meth:`process` turn. The skill must be discoverable in the agent's
    skill registry (loaded from configured directories or plugins).

    Args:
      skill_name: Name of the skill to invoke (bare or namespaced).
      prompt: The user's task. Sent as the user message after the skill
        context is injected. May be empty when the skill content alone is
        enough to drive the turn.
      args: Optional arguments forwarded to the skill's invocation block.

    Returns:
      The assistant's response string for the turn.
    """
    resolved = self._resolve_skill_name(skill_name)
    self.inject_skill_context(resolved, args or None)
    return await self.process(prompt)

  def _resolve_skill_name(self, skill_name: str) -> str:
    """Resolve a skill name to its registry key.

    Accepts either the full registry key (``"ns:skill"``) or a bare simple
    name (``"skill"``). When a bare name matches exactly one registered skill
    (across any namespace) that key is used; when it matches multiple, the
    first one (alphabetically) is used. Raises :class:`SkillError` if no
    match is found.
    """
    resolved = self.skills.resolve(skill_name)
    if resolved:
      return resolved
    available = ", ".join(sorted(self.skills.names))
    raise SkillError(
      skill_name,
      f"Unknown skill. Available skills: {available}" if available else "Unknown skill",
    )

  @staticmethod
  def filter_skills(registry: SkillRegistry, requested: list[str]) -> None:
    """Keep only ``requested`` skills in ``registry``; raise on unknown names.

    Mutates ``registry`` in place. Bare names try the ``yoker:`` namespace as
    a fallback; namespaced names must match exactly.
    """
    available = {name.lower(): name for name in registry.data.keys()}
    keep: set[str] = set()
    for name in requested:
      normalized = name.lower()
      actual = (
        available.get(normalized)
        if ":" in normalized
        else available.get(normalized) or available.get(f"yoker:{normalized}")
      )
      if actual is None:
        raise SkillError(
          name,
          f"Unknown skill. Available skills: {', '.join(sorted(registry.names))}"
          if registry.names
          else "Unknown skill (no skills loaded).",
        )
      keep.add(actual)
    for key in [k for k in list(registry.data.keys()) if k not in keep]:
      del registry.data[key]

  @property
  def guardrail(self) -> ReadPathGuardrail:
    """Return the read path guardrail for file system operations.

    Returns:
        ReadPathGuardrail: The guardrail instance for path validation.
    """
    guardrail = self._guardrails.get("path_read")
    if guardrail is None:
      raise RuntimeError("Path guardrail not initialized")
    # Type narrow: we know path_read is always ReadPathGuardrail
    return guardrail  # type: ignore

  # ------------------------------------------------------------------
  # Idle-timeout tracking
  # ------------------------------------------------------------------

  @property
  def idle_seconds(self) -> float:
    """Seconds since the last activity (LLM chunk received from the backend)."""
    return time.monotonic() - self._last_activity

  def _touch_activity(self) -> None:
    """Reset the idle timer to now.

    Called from ``_processing.py`` on every ChatChunk received from the
    backend during ``_consume_stream``. Also called once before starting
    the watchdog to reset the timer at the beginning of each LLM streaming
    cycle.
    """
    self._last_activity = time.monotonic()

  def _start_idle_watchdog(self, timeout_seconds: int) -> None:
    """Start the idle-timeout watchdog for the current LLM streaming cycle.

    The watchdog polls ``idle_seconds`` every 0.5s. If the agent has
    been idle for ``timeout_seconds`` or more, the watchdog:

    1. Sets ``_timed_out = True`` and cancels ``_process_task``
    3. Returns (the watchdog task completes)

    The consumer catches the ``CancelledError``, sees ``_timed_out`` is
    True, sets ``TimeoutError`` on the future, and goes back to waiting
    on the queue — the agent stays alive for the next ``process()`` call.

    The watchdog is started in ``process_message`` before each
    ``_consume_stream`` call and stopped after it completes.
    """
    if self._idle_watchdog_task is not None and not self._idle_watchdog_task.done():
      self._idle_watchdog_task.cancel()

    self._idle_watchdog_task = asyncio.ensure_future(self._idle_watchdog(timeout_seconds))

  def _stop_idle_watchdog(self) -> None:
    """Cancel the idle-timeout watchdog (called after _consume_stream completes)."""
    if self._idle_watchdog_task is not None and not self._idle_watchdog_task.done():
      self._idle_watchdog_task.cancel()
    self._idle_watchdog_task = None

  async def _idle_watchdog(self, timeout_seconds: int) -> None:
    """Poll ``idle_seconds`` and cancel the consumer on timeout.

    Runs as a background task alongside ``process_message``. Polls
    every 0.5s. When the idle threshold is reached:

    1. Sets ``_timed_out = True`` so the consumer knows this cancellation
       is a timeout (not an external aclose) and sets ``TimeoutError`` on
       the future instead of ``CancelledError``.
    2. Cancels ``_process_task`` (stops the in-flight ``_consume_stream``).
    3. Fires a ``TimeoutEvent`` (fire-and-forget via
       ``asyncio.ensure_future`` to avoid blocking on async event
       handlers).

    The consumer sets ``TimeoutError`` on the future and goes back to
    waiting on the queue — the agent stays alive for the next
    ``process()`` call.
    """
    try:
      while True:
        await asyncio.sleep(0.5)
        if self.idle_seconds >= timeout_seconds:
          self._timed_out = True
          if self._process_task is not None and not self._process_task.done():
            self._process_task.cancel()
          idle = self.idle_seconds
          asyncio.ensure_future(
            emit(
              TimeoutEvent(
                type=EventType.AGENT_TIMEOUT,
                idle_seconds=idle,
                timeout_seconds=timeout_seconds,
              ),
              self._event_handlers,
            )
          )
          # Telemetry: error record for the timeout (R1 — error/retry
          # counts in the rollup). Best-effort, never raises.
          log_error_usage(
            self,
            source="idle_watchdog",
            message=f"LLM stream idle for {idle:.1f}s (timeout {timeout_seconds}s)",
            detail={"idle_seconds": idle, "timeout_seconds": timeout_seconds},
          )
          return
    except asyncio.CancelledError:
      # Normal shutdown — the consumer completed or aclose was called.
      pass

  def abort(self) -> bool:
    """Request a clean abort of the in-flight turn, if any.

    Semantics:

    - LLM streaming in flight → the stream is cancelled now (partial
      output is discarded); the turn ends immediately without an extra
      LLM call.
    - Tool(s) in flight → the currently executing tool runs to
      completion and its result is recorded in the context; no further
      LLM call is made. Remaining tool calls in the batch are recorded
      as aborted tool results.
    - No turn in flight → no-op, returns ``False``.

    The agent stays alive either way: the awaiting ``process()`` caller
    sees :class:`~yoker.exceptions.TurnAbortedError` and the next
    ``process()`` call starts a fresh turn. Idempotent and safe to call
    from signal handlers and other tasks.

    Returns:
        ``True`` if an in-flight turn was aborted, ``False`` otherwise.
    """
    if self._turn_phase is None:
      return False
    self._abort_requested = True
    if self._turn_phase == "streaming":
      if self._process_task is not None and not self._process_task.done():
        self._process_task.cancel()
    # In "tools" phase the running tool is left alone; the processing
    # loop observes `_abort_requested` between tool calls and stops.
    return True

  @property
  def abort_requested(self) -> bool:
    """``True`` once an abort has been requested for the current turn."""
    return self._abort_requested

  async def process(self, message: str) -> str:
    """Process a single message and return the response.

    Concurrent ``process()`` calls on the same agent are serialized via an
    internal ``asyncio.Queue``. When a turn is in flight, additional calls
    wait in the queue and are processed strictly one at a time — the
    backend never sees parallel ``chat_stream`` invocations on the same
    agent. The public API is unchanged: callers simply
    ``await agent.process(msg)`` and the
    queueing is transparent.

    Cancels the consumer task on cancellation, propagating
    ``CancelledError`` to the awaiting caller.
    """
    if self._process_queue is None:
      # First use: create the machinery on the current loop.
      self._process_queue = asyncio.Queue()
      self._process_loop = asyncio.get_running_loop()
      self._process_task = asyncio.ensure_future(self._process_consumer())
    else:
      loop = asyncio.get_running_loop()
      if loop is not self._process_loop:
        if self._process_loop is not None and self._process_loop.is_closed():
          # Sequential cross-loop reuse (e.g. one asyncio.run() per turn
          # from a sync wrapper): the old loop was torn down, killing the
          # old consumer task. The old queue's waiters/futures are bound
          # to the dead loop and can never be delivered — discarding them
          # is the only correct action. Rebuild all machinery here.
          self._process_queue = self._reset_process_machinery()
          self._process_loop = loop
        else:
          raise ConcurrentLoopError(
            "Agent used from a second, still-running event loop; sequential "
            "loops (e.g. one asyncio.run() per turn) are supported, but "
            "concurrent use across two live loops is not."
          )
    loop = asyncio.get_running_loop()
    future: asyncio.Future[str] = loop.create_future()
    await self._process_queue.put((message, future))
    if self._process_task is None or self._process_task.done():
      # Normally unreachable: the consumer is (re)started with the queue.
      # Defensive path only, for a task that ended for an unknown reason
      # without its loop being closed.
      self._process_task = asyncio.ensure_future(self._process_consumer())
    try:
      return await future
    except asyncio.CancelledError:
      # The caller cancelled. Drop the request if pending; the consumer
      # handles in-flight cancellation via the future.
      if not future.done():
        future.cancel()
      raise

  async def _process_consumer(self) -> None:
    """Background consumer that processes queued requests one at a time.

    Loops indefinitely waiting on the queue; each (message, future) pair is
    processed by ``process_message`` and the result (or exception) is
    set on the future so the awaiting ``process()`` caller sees it. The
    consumer stays alive between requests (blocking on ``queue.get()``)
    and is cleaned up via task cancellation when the agent is garbage
    collected or the event loop closes.

    The idle-timeout watchdog is managed inside ``process_message`` —
    scoped to the LLM streaming phase only. Between requests (blocking on
    ``queue.get()``), no watchdog runs.
    """
    assert self._process_queue is not None
    while True:
      try:
        message, future = await self._process_queue.get()
      except asyncio.CancelledError:
        # Cancel any pending futures so their awaiters see cancellation.
        while not self._process_queue.empty():
          _, pending = self._process_queue.get_nowait()
          if not pending.done():
            pending.cancel()
        raise
      try:
        result = await process_message(self, message)
        if not future.done():
          future.set_result(result)
      except asyncio.CancelledError:
        self._stop_idle_watchdog()
        if self._timed_out:
          # Idle-watchdog timeout: set TimeoutError on the future so the
          # process() caller sees a recoverable error (not CancelledError).
          # The consumer goes back to waiting on the queue — the agent
          # stays alive for the next process() call.
          self._timed_out = False
          if not future.done():
            future.set_exception(TimeoutError("Agent idle timeout"))
        elif self._abort_requested:
          # User/harness abort: fail this one turn with TurnAbortedError.
          # The consumer goes back to waiting on the queue — the agent
          # stays alive for the next process() call.
          if not future.done():
            future.set_exception(TurnAbortedError())
        else:
          # External cancellation (aclose or caller cancel): propagate
          # CancelledError to the awaiting process() caller, then
          # re-raise to terminate the consumer.
          if not future.done():
            future.cancel()
          raise
      except BaseException as exc:
        # Catch BaseException (not just Exception) so the future is
        # always resolved — otherwise process() hangs forever waiting
        # on an unresolved future and aclose() is never reached.
        self._stop_idle_watchdog()
        if not future.done():
          future.set_exception(exc)
      finally:
        self._process_queue.task_done()

  def _reset_process_machinery(self) -> asyncio.Queue[tuple[str, asyncio.Future[str]]]:
    """Discard dead-loop process machinery and create fresh pieces.

    Called from ``process()`` when the loop the machinery was created on
    has been closed (sequential cross-loop reuse, e.g. one
    ``asyncio.run(agent.process(msg))`` per turn from a sync wrapper).
    The old loop's teardown already killed the old consumer task; this
    helper drains any futures still enqueued on the dead loop (their
    awaiters are gone with it — cancellation is best-effort so that
    ``future.cancel()`` on a dead-loop future does not raise), starts
    a new consumer on the current loop, clears the idle-watchdog
    artifact, and returns the fresh queue for the caller to install.

    Returns:
        The newly created :class:`asyncio.Queue` bound to the current loop.
    """
    if self._process_queue is not None:
      while not self._process_queue.empty():
        _, pending = self._process_queue.get_nowait()
        if not pending.done():
          try:
            pending.cancel()
          except RuntimeError:
            # Future bound to the dead loop; best-effort cancellation only.
            pass
    self._stop_idle_watchdog()
    self._idle_watchdog_task = None
    self._process_task = asyncio.ensure_future(self._process_consumer())
    return asyncio.Queue()

  async def aclose(self) -> None:
    """Cancel the background process-consumer task if still running.

    Called by :meth:`yoker.session.Session.release` when a spawned agent is
    finished, and by :meth:`yoker.session.Session.__aexit__` for all active
    agents. Without this, the ``_process_consumer`` coroutine — an infinite
    ``while True`` loop blocked on ``queue.get()`` — outlives the Agent object
    and triggers a ``"Task was destroyed but it is pending!"`` warning when
    the GC collects the agent.

    A :meth:`__del__` safety net also cancels the task if aclose() was never
    called (e.g. an exception prevented the finally block from running).
    """
    self._stop_idle_watchdog()
    if self._process_task is not None and not self._process_task.done():
      self._process_task.cancel()
      try:
        await self._process_task
      except asyncio.CancelledError:
        pass
    self._process_task = None
    # Drain pipeline hooks (§4.5): optional close() per (source, hook) pair,
    # exceptions logged, never propagated — aclose() must always complete.
    for source, hook in getattr(self, "_pipeline_hooks", None) or []:
      method = getattr(hook, "close", None)
      if method is None:
        continue
      try:
        if asyncio.iscoroutinefunction(method):
          await method()
        else:
          method()
      except Exception as e:
        logger.warning("pipeline_hook_close_error", plugin=source, error=str(e))

  def __del__(self) -> None:
    """Safety net: cancel the process-consumer and watchdog tasks if still pending.

    If aclose() was never called (e.g. an exception prevented the finally
    block from running, or the caller forgot to call aclose()), the
    _process_consumer task — an infinite loop blocked on queue.get() —
    would be destroyed by GC while still pending, triggering the
    "Task was destroyed but it is pending!" warning.

    This __del__ cancels both the watchdog and consumer tasks as a last
    resort. It cannot await the cancellation (no event loop in __del__),
    so it just calls cancel() to mark the tasks for cancellation. The
    event loop will clean them up during shutdown.
    """
    for task_attr in ("_idle_watchdog_task", "_process_task"):
      task = getattr(self, task_attr, None)
      if task is not None and not task.done():
        task.cancel()

  def inject_skill_context(self, skill_name: str, args: str | None = None) -> None:
    """Inject skill context into the conversation."""
    from yoker.skills import format_invocation_block

    resolved_name = self.skills.resolve(skill_name)
    skill = self.skills.data.get(resolved_name) if resolved_name else None
    if skill is None:
      available = ", ".join(self.skills.names)
      raise SkillError(
        skill_name,
        f"Unknown skill. Available skills: {available}" if available else "Unknown skill",
      )

    self.context.add_message("user", format_invocation_block(skill, args or ""))
    logger.info(
      "skill context injected",
      skill_name=skill_name,
      skill_full_name=skill.name,
      resolved_name=resolved_name,
      has_args=bool(args),
    )

  def _warn_missing_tools(self) -> None:
    """Log warnings for agent-definition tools not present in the registry.

    Built-in tools may omit the ``yoker:`` prefix and are matched
    case-insensitively. Plugin tools must be referenced with their full
    namespaced name. When ``tools is ALL_TOOLS`` (the ``[]`` sentinel) the
    loop body doesn't execute — there is nothing to warn about.

    Session-injected tools (``agent``, ``send_message``, ``release_agent``,
    ``stats``) are registered AFTER construction by ``Session.inject_tools``
    and are therefore not in the registry yet — they are recognized by name
    here (bare or ``yoker:``-prefixed, matching the spelling tolerance the
    session filter applies) so an explicit grant does not warn
    "unavailable".
    """
    if not self.definition.tools:
      return  # ALL_TOOLS ([]) or explicit [] — nothing to check
    available = {name.lower() for name in self.tools.names}
    # Session-injected tools live behind the yoker: namespace but are
    # registered post-construction; treat bare grants as satisfied.
    session_injected = {
      "yoker:agent",
      "yoker:send_message",
      "yoker:release_agent",
      "yoker:stats",
    }

    missing: list[str] = []

    for requested in self.definition.tools:
      normalized = requested.lower()
      if ":" in normalized:
        matched = normalized in available or normalized in session_injected
      else:
        bare = f"yoker:{normalized}"
        matched = normalized in available or bare in available or bare in session_injected
      if not matched:
        missing.append(requested)

    if missing:
      logger.warning(
        "agent tools unavailable",
        agent=self.definition.name,
        missing_tools=missing,
        available_tools=list(self.tools.names),
      )

  def _validate_definition(self) -> None:
    """Validate the resolved agent definition against config constraints.

    Logs warnings returned by :func:`validate_agent_definition`. Never raises
    — the runtime ``_warn_missing_tools`` check stays authoritative for tool
    availability. Called once after the definition is resolved so the static
    validator (previously only invoked from tests) is on the runtime path.
    """
    warnings = validate_agent_definition(self.definition, self.config.tools)
    for warning in warnings:
      logger.warning(
        "agent_validation_warning",
        agent=self.definition.name,
        warning=warning,
      )

  def _filter_tools_by_definition(self) -> None:
    """Filter the tool registry according to the agent definition.

    Three branches:

    - ``tools is ALL_TOOLS`` (no ``tools`` line / no ``tools`` kwarg / default
      ``AgentDefinition()``): keep every config-enabled tool. Emit a visible
      WARN ``agent_tools_default_granted`` so operators notice agents that
      silently gain all tools by omission. The sentinel is resolved HERE
      (the single ``is ALL_TOOLS`` spot) to the real list of tool names so
      downstream code (UI, validator, etc.) sees a plain list.
    - ``tools == []`` (``tools:``/``null``/``~``/``""``/``[]`` /
      ``AgentDefinition(tools=None|[])``): clear the registry — the agent has
      no tools.
    - Non-empty ``tools``: keep only the matching tools (case-insensitive,
      with the ``yoker:`` prefix handled for built-ins).
    """
    tools = self.definition.tools
    # Branch 1: tools is ALL_TOOLS → grant all config-enabled tools.
    # This is the ONE spot that checks `is ALL_TOOLS` and resolves the
    # sentinel to a plain list of all tool names on the definition.
    if tools is ALL_TOOLS:
      all_names = list(self.tools.names)
      self.definition.tools = all_names
      logger.warning(
        "agent_tools_default_granted",
        agent=self.definition.name,
        tool_count=len(self.tools),
        tools=all_names,
      )
      return

    # Branch 2: tools explicitly empty → no tools.
    if not tools:
      logger.debug(
        "agent_tools_empty",
        agent=self.definition.name,
        cleared_tools=list(self.tools.names),
      )
      self.tools.clear()
      return

    # Branch 3: filter to the requested tools.
    requested = set()
    for tool_name in tools:
      normalized = tool_name.lower()
      if ":" in normalized:
        requested.add(normalized)
      else:
        # Add both with and without yoker: prefix for built-in tools.
        requested.add(normalized)
        requested.add(f"yoker:{normalized}")

    to_remove = [tool_name for tool_name in self.tools.names if tool_name.lower() not in requested]
    if to_remove:
      for tool_name in to_remove:
        del self.tools.data[tool_name]
      logger.debug(
        "agent_tools_filtered",
        agent=self.definition.name,
        kept_tools=list(self.tools.names),
        removed_tools=to_remove,
      )

  def _resolve_agent_definition(
    self, definition: "AgentDefinition | None", path: Path | str | None
  ) -> AgentDefinition:
    """Resolve the agent definition from explicit value, path, config or default.

    The Agent is Session-agnostic: it resolves definitions only from an
    explicit ``definition``/``path`` argument or from ``config.agent.name`` /
    ``config.agents.definition`` when they point at a filesystem path.
    Name-based registry resolution (through ``session.agents``) is handled by
    the Session layer, which passes the resolved ``agent_definition`` here.
    """
    if definition is not None:
      logger.info("agent definition provided", name=definition.name)
      return definition

    reference: str | None = None
    if path:
      reference = str(path)
    elif self.config.agent.name:
      reference = self.config.agent.name
    elif self.config.agents.definition:
      reference = self.config.agents.definition
    else:
      # not provided, not in config — the bundled primary definition
      # (yoker/agents/definitions/primary.md). Falls back to the schema
      # default only when the bundled file cannot be loaded (packaging
      # problem), keeping AgentDefinition() constructible in tests.
      try:
        return load_builtin_primary_definition()
      except Exception:
        return AgentDefinition()

    # An existing filesystem path is loaded directly. A non-path reference is
    # a name that must be resolved by the Session layer before constructing
    # the Agent (the Agent has no registry of its own).
    file_path = Path(reference).expanduser()
    if file_path.exists() and file_path.is_file():
      try:
        definition = load_agent_definition(reference)
        logger.info("agent definition loaded", reference=reference, name=definition.name)
        return definition
      except ValueError:
        logger.warning("agent definition not found", definition=reference)
        raise

    logger.warning(
      "agent definition not resolvable",
      definition=reference,
      reason="no registry available on a Session-agnostic Agent",
    )
    raise ValueError(
      f"Agent definition '{reference}' cannot be resolved by a standalone Agent. "
      "Pass an explicit agent_definition=, an agent_path= to a file, or construct "
      "the Agent within a Session so the Session can resolve the name."
    )

  def _resolve_model(self) -> str:
    """Determine the model to use from agent definition or config."""
    if self.definition and self.definition.model:
      logger.info(
        "model from agent definition", model=self.definition.model, agent=self.definition.name
      )
      return self.definition.model

    # Read from the active provider's config
    # Validation in BackendConfig.__post_init__ ensures config is always set
    sub_config = self.config.backend.config
    model = sub_config.model

    if not model:
      raise ValueError(
        f"No model specified for provider '{self.config.backend.provider}'. "
        "Specify a model in the agent definition or configure the provider."
      )

    logger.info("model from config", model=model, provider=self.config.backend.provider)
    return model

  def _create_tool_backends(self) -> dict[str, Any]:
    """Create tool backends for web tools.

    Delegates to the backend's create_tool_backends() method if available.

    Returns:
      A dict mapping tool names to backend instances. May be empty.
    """
    backends: dict[str, Any] = {}

    # Delegate to backend if it supports tool backends
    if hasattr(self._backend, "create_tool_backends"):
      backends = self._backend.create_tool_backends()  # type: ignore

    return backends

  def _load_skills(self) -> None:
    """Load skills from configured directories into the registry."""
    for namespace, directory in self.config.skills.iter_directories():
      try:
        new_skills = load_skills(directory, namespace=namespace).items()
        for _, skill in new_skills:
          self.skills.register(skill)
        logger.info("skills loaded", count=len(new_skills), source=directory, namespace=namespace)
      except Exception as e:
        logger.warning("loading skills failed", directory=directory, error=str(e))
