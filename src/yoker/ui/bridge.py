"""UIBridge event dispatcher.

This module provides the bridge between agent events and the UIHandler
protocol, dispatching events to appropriate UI methods.

The bridge handles both wrapped (:class:`yoker.events.SessionEvent`) and
unwrapped (bare :class:`Event`) events. When a ``SessionEvent`` envelope is
received, the inner ``event`` is dispatched unchanged and the envelope's
``agent_id`` is available for tagging/display. Session-level events
(``AGENT_SPAWNED``, ``AGENT_FINISHED``) are dispatched to the optional
``UIHandler.agent_spawned`` / ``agent_finished`` methods, guarded by
``hasattr`` so handlers that do not implement them are unaffected.
"""

from __future__ import annotations

from collections.abc import Callable

from yoker.events.session_event import SessionEvent
from yoker.events.types import (
  Event,
  EventType,
)
from yoker.ui.agent_display import AgentDisplay
from yoker.ui.handler import UIHandler


class UIBridge:
  """Bridge between agent events and UIHandler.

  Receives events from Agent (or wrapped in SessionEvent from a Session)
  and calls appropriate UIHandler methods. This allows the agent to remain
  independent of UI implementation details.
  """

  def __init__(self, ui_handler: UIHandler, primary_agent_id: str | None = None):
    """Initialize bridge with UI handler.

    Args:
      ui_handler: The UI handler to dispatch events to.
      primary_agent_id: The primary agent's id, used for display in the
        stats line when bare events (not wrapped in SessionEvent) arrive.
    """
    self.ui = ui_handler
    # The agent_id from the most recent SessionEvent envelope, or the
    # primary agent's id when the bridge is on the single-agent (bare event)
    # path. Available for tagging/display by UI handlers that opt in.
    self._primary_agent_id: str | None = primary_agent_id
    self._current_agent_id: str | None = primary_agent_id
    # Callback to resolve agent_id → AgentDisplay. Set by the CLI after
    # session construction via ``set_agent_resolver``.
    self._agent_resolver: Callable[[str], AgentDisplay | None] | None = None
    # Cached primary AgentDisplay (built once when the resolver is set).
    self._primary_display: AgentDisplay | None = None

  def set_agent_resolver(self, resolver: Callable[[str], AgentDisplay | None]) -> None:
    """Set the callback that resolves agent_id strings to AgentDisplay.

    Called by the CLI after session construction. The resolver typically
    looks up the agent in the session's ``_agents_map`` and projects it
    to an :class:`AgentDisplay`.

    Args:
      resolver: A callable that takes an agent_id string and returns an
        ``AgentDisplay`` (or None if the agent is no longer active).
    """
    self._agent_resolver = resolver
    if self._primary_agent_id is not None:
      self._primary_display = resolver(self._primary_agent_id)

  def _current_display(self) -> AgentDisplay | None:
    """Resolve the current agent_id to an AgentDisplay, or None."""
    aid = self._current_agent_id
    if aid is None or self._agent_resolver is None:
      return None
    if aid == self._primary_agent_id:
      return self._primary_display
    return self._agent_resolver(aid)

  async def __call__(self, event: Event | SessionEvent) -> None:
    """Handle event by dispatching to UI handler.

    ``SessionEvent`` envelopes are unpacked: the inner ``event`` is
    dispatched to the existing UIHandler methods unchanged, and the
    envelope's ``agent_id`` is recorded on the bridge for any subsequent
    tagging. Bare events (single-agent path) are dispatched as today.

    SESSION_START and SESSION_END are no-ops here — the UI's ``start`` /
    ``shutdown`` are called directly by the caller. AGENT_SPAWNED and
    AGENT_FINISHED dispatch to the optional ``agent_spawned`` /
    ``agent_finished`` UIHandler methods when present.

    Args:
      event: Event to handle (bare ``Event`` or ``SessionEvent`` envelope).
    """
    if isinstance(event, SessionEvent):
      inner = event.event
      self._current_agent_id = event.agent_id
      await self._dispatch(inner)
      return
    self._current_agent_id = self._primary_agent_id
    await self._dispatch(event)

  async def _dispatch(self, event: Event) -> None:
    """Dispatch a bare (unwrapped) event to the UI handler."""
    agent = self._current_display()
    match event.type:
      case EventType.TURN_START:
        self._maybe_start_processing()
      case EventType.TURN_END:
        self._handle_turn_end(event)
      case EventType.THINKING_START:
        self.ui.start_thinking_stream(agent=agent)
      case EventType.THINKING_CHUNK:
        self.ui.stream_thinking(event.text)  # type: ignore[attr-defined]
      case EventType.THINKING_END:
        self.ui.end_thinking_stream(event.total_length)  # type: ignore[attr-defined]
      case EventType.CONTENT_START:
        self.ui.start_content_stream(agent=agent)
      case EventType.CONTENT_CHUNK:
        # Use getattr to safely access content_type with fallback
        content_type = getattr(event, "content_type", "text/plain")
        self.ui.stream_content(event.text, content_type)  # type: ignore[attr-defined]
      case EventType.CONTENT_END:
        self.ui.end_content_stream(event.total_length)  # type: ignore[attr-defined]
      case EventType.TOOL_CALL:
        self.ui.output_tool_call(
          event.tool_name,  # type: ignore[attr-defined]
          event.arguments,  # type: ignore[attr-defined]
          agent=agent,
        )
      case EventType.TOOL_RESULT:
        self.ui.output_tool_result(
          event.tool_name,  # type: ignore[attr-defined]
          event.success,  # type: ignore[attr-defined]
          event.result,  # type: ignore[attr-defined]
          has_content=event.has_content,  # type: ignore[attr-defined]
        )
        # Restart the processing spinner for the next step (model is
        # processing the tool result and deciding what to do next).
        self._maybe_start_processing()
      case EventType.TOOL_CONTENT:
        self.ui.output_tool_content(
          event.tool_name,  # type: ignore[attr-defined]
          event.operation,  # type: ignore[attr-defined]
          event.path,  # type: ignore[attr-defined]
          event.content,  # type: ignore[attr-defined]
          event.content_type,  # type: ignore[attr-defined]
          event.metadata,  # type: ignore[attr-defined]
        )
      case EventType.COMMAND:
        self.ui.output_command_result(event.result)  # type: ignore[attr-defined]
      case EventType.AGENT_SPAWNED:
        self._maybe_agent_lifecycle(event, "agent_spawned")
      case EventType.AGENT_FINISHED:
        self._maybe_agent_lifecycle(event, "agent_finished")
      case EventType.TURN_ABORTED:
        # The turn was aborted (user pressed Esc Esc, or a harness called
        # abort()). Stop the processing spinner and let the handler render
        # a notice if it supports it.
        self._handle_turn_aborted(event)
      case EventType.AGENT_TIMEOUT:
        # The idle watchdog fired — show a timeout notice if the handler
        # supports it, otherwise let the TimeoutError propagate to the
        # caller (which already handles it).
        handler = getattr(self.ui, "agent_timeout", None)
        if handler is not None:
          agent = self._current_display()
          if agent is None:
            agent = AgentDisplay(id="", name="")
          handler(agent)
      case EventType.CONTEXT_OVERFLOW:
        # Context overflow truncation fired — surface it via an optional
        # ``output_context_overflow`` handler method, guarded by ``getattr``
        # so handlers that do not implement it are unaffected.
        handler = getattr(self.ui, "output_context_overflow", None)
        if handler is not None:
          handler(
            dropped_count=event.dropped_count,  # type: ignore[attr-defined]
            estimated_tokens=event.estimated_tokens,  # type: ignore[attr-defined]
            max_tokens=event.max_tokens,  # type: ignore[attr-defined]
            message_count=event.message_count,  # type: ignore[attr-defined]
            first_remaining=getattr(event, "first_remaining", None),
            target_tokens=getattr(event, "target_tokens", None),
            stages=getattr(event, "stages", None) or [],
            sent_count=getattr(event, "sent_count", None),
            remaining_estimated_tokens=getattr(event, "remaining_estimated_tokens", None),
            run_id=getattr(event, "run_id", None),
            floor_tokens=getattr(event, "floor_tokens", None),
            target_clamped=getattr(event, "target_clamped", False),
          )
      case EventType.HOOK_APPLIED:
        # Pipeline hook contributions applied for this turn — surface them
        # via an optional ``output_hook_applied`` handler method, guarded by
        # ``getattr`` so handlers that do not implement it are unaffected.
        # Passes the FULL per-item audit list (plugin/outcome/ephemeral/
        # content), including rejected contributions.
        handler = getattr(self.ui, "output_hook_applied", None)
        if handler is not None:
          handler(event.contributions)  # type: ignore[attr-defined]
      case EventType.SESSION_START | EventType.SESSION_END | EventType.AGENT_MESSAGE:
        # No UI action for these session-level events.
        pass
      case _:
        # Unknown event type - ignore
        pass

  def _handle_turn_aborted(self, event: Event) -> None:
    """Handle an aborted turn: stop the spinner and surface a notice.

    Mirrors :meth:`_handle_turn_end` but for the abort path — no usage
    stats to render, just stop the processing indicator and let an
    optional handler method (``turn_aborted``) render the notice.

    Args:
      event: TurnAbortedEvent with the abort ``phase`` ("streaming" |
        "tools") and ``reason``.
    """
    stop = getattr(self.ui, "stop_processing", None)
    if stop is not None:
      stop()
    stop_tool = getattr(self.ui, "stop_tool_execution_status", None)
    if stop_tool is not None:
      stop_tool()
    handler = getattr(self.ui, "turn_aborted", None)
    if handler is not None:
      handler(
        getattr(event, "phase", "streaming"),
        getattr(event, "reason", "user"),
      )

  def _handle_turn_end(self, event: Event) -> None:
    """Handle turn end event by outputting stats.

    Also stops the processing spinner if it is still active (e.g. the
    model produced no visible output — only tool calls with results).

    Args:
      event: TurnEndEvent with statistics.
    """
    stop = getattr(self.ui, "stop_processing", None)
    if stop is not None:
      stop()
    usage_limits = getattr(event, "usage_limits", None)
    self.ui.output_stats(
      duration_ms=event.total_duration_ms,  # type: ignore[attr-defined]
      prompt_tokens=event.prompt_eval_count,  # type: ignore[attr-defined]
      eval_tokens=event.eval_count,  # type: ignore[attr-defined]
      usage_limits=usage_limits,
      agent=self._current_display(),
      context_estimate=getattr(event, "context_estimate", None),
      context_max_tokens=getattr(event, "context_max_tokens", None),
      context_target_tokens=getattr(event, "context_target_tokens", None),
    )

  def _maybe_start_processing(self) -> None:
    """Start the processing spinner if the UI handler supports it.

    ``start_processing`` is an optional protocol method (see
    :mod:`yoker.ui.handler`). Handlers that do not implement it (e.g.
    :class:`yoker.ui.batch.BatchUIHandler`) are silently skipped — the
    call is guarded by ``hasattr``.
    """
    handler = getattr(self.ui, "start_processing", None)
    if handler is not None:
      handler()

  def _maybe_agent_lifecycle(self, event: Event, method: str) -> None:
    """Dispatch an agent lifecycle event to an optional UIHandler method.

    ``agent_spawned`` / ``agent_finished`` are optional protocol methods.
    Handlers that do not implement them (e.g. ``BatchUIHandler``) are
    silently skipped — the call is guarded by ``hasattr`` so no
    ``AttributeError`` is raised.

    Args:
      event: The lifecycle event (``AgentSpawnedEvent`` / ``AgentFinishedEvent``).
      method: The optional UIHandler method name (``"agent_spawned"`` or
        ``"agent_finished"``).
    """
    handler = getattr(self.ui, method, None)
    if handler is None:
      return
    # Both events carry ``agent_id``; resolve to AgentDisplay for the
    # handler to render with name/color.
    agent_id = getattr(event, "agent_id", "")
    agent = None
    if agent_id and self._agent_resolver is not None:
      agent = self._agent_resolver(agent_id)
    if agent is not None:
      handler(agent)
    else:
      # Fallback: agent no longer active or resolver not set.
      handler(AgentDisplay(id=agent_id, name=agent_id))
