"""Batch UI handler implementation.

Uses stdin/stdout/stderr channels with no formatting. Preserves ANSI codes
from LLM output. Supports predefined input messages for scripted execution.
"""

from __future__ import annotations

import sys
from typing import Any, TextIO

from yoker.core import Agent
from yoker.ui.agent_display import AgentDisplay
from yoker.ui.formatting import format_tool_args
from yoker.ui.handler import UIHandler


class BatchUIHandler(UIHandler):
  """Batch UI for non-interactive execution.

  Output channels:
    - Content -> stdout
    - Thinking, tool calls, tool results, tool content, errors, stats -> stderr

  Input:
    - From predefined messages (set_input_messages)
    - From stdin (one message per line)

  No formatting - preserves ANSI from LLM.
  """

  def __init__(
    self,
    show_thinking: bool = False,
    show_tool_calls: bool = False,
    show_stats: bool = False,
    stdin: TextIO | None = None,
    stdout: TextIO | None = None,
    stderr: TextIO | None = None,
  ) -> None:
    """Initialize the batch UI handler.

    Args:
      show_thinking: Whether to display thinking output on stderr.
      show_tool_calls: Whether to display tool call info on stderr.
      show_stats: Whether to display turn statistics on stderr.
      stdin: Input stream (default: sys.stdin).
      stdout: Output stream for content (default: sys.stdout).
      stderr: Output stream for diagnostics (default: sys.stderr).
    """
    self.show_thinking = show_thinking
    self.show_tool_calls = show_tool_calls
    self.show_stats = show_stats

    # Streams
    self._stdin = stdin if stdin is not None else sys.stdin
    self._stdout = stdout if stdout is not None else sys.stdout
    self._stderr = stderr if stderr is not None else sys.stderr

    # Predefined input source
    self._input_source: list[str] | None = None
    self._input_index = 0

  def set_input_messages(self, messages: list[str]) -> None:
    """Set predefined input messages.

    Args:
      messages: List of input messages to return sequentially from get_input.
    """
    self._input_source = messages
    self._input_index = 0

  # === Lifecycle ===

  async def start(self, agent: Agent) -> None:
    """Start batch UI session.

    Args:
      agent: The Agent instance this UI session is serving.
    """
    # Minimal output for batch mode - only if showing thinking
    if self.show_thinking:
      print(f"# Model: {agent.model}", file=self._stderr)

  async def shutdown(self, reason: str) -> None:
    """End batch UI session.

    Args:
      reason: Reason for ending ("quit", "error", "interrupt", "complete").
    """
    # No output for batch mode
    pass

  # === Input ===

  async def get_input(self, prompt: str = "> ") -> str | None:
    """Get user input from predefined source or stdin.

    Args:
      prompt: Prompt string (ignored in batch mode).

    Returns:
      User input string, or None if end of input (EOF).
    """
    if self._input_source is not None:
      # Predefined messages
      if self._input_index >= len(self._input_source):
        return None
      message = self._input_source[self._input_index]
      self._input_index += 1
      return message

    # Read from stdin
    try:
      line = self._stdin.readline()
      if not line:
        return None
      return line.rstrip("\n")
    except EOFError:
      return None

  async def get_secret_input(self, prompt: str = "> ") -> str | None:
    """Get secret user input.

    In batch mode there is no terminal echo to mask; this reads a line from
    stdin like :meth:`get_input`. The wizard is not invoked in
    non-interactive mode, so this is effectively a safety net for scripted
    interactive runs.

    Args:
      prompt: Prompt string (ignored in batch mode).

    Returns:
      User input string, or None if end of input (EOF).
    """
    return await self.get_input(prompt)

  def output_info(self, text: str) -> None:
    """Output an informational text block to stdout.

    Args:
      text: Informational text (may contain newlines).
    """
    print(text, file=self._stdout)

  def turn_aborted(self, phase: str = "streaming", reason: str = "user") -> None:
    """Notice that the current turn was aborted.

    Args:
      phase: Where the abort landed: ``"streaming"`` or ``"tools"``.
      reason: Why the abort happened (``"user"`` today).
    """
    if phase == "tools":
      self.output_info("Turn aborted — the running tool finished; no further LLM call.")
    else:
      self.output_info("Turn aborted.")

  async def output_step_title(self, step: int, total: int, title: str) -> None:
    """Output a wizard step title as plain text.

    Batch mode renders no markup. A leading blank line is emitted before the
    title for every step after the first (``step > 1``) so consecutive steps
    are visually separated, mirroring the interactive handler.

    Args:
      step: 1-based step index.
      total: Total number of steps in the wizard flow.
      title: Human-readable step title.
    """
    if step > 1:
      print(file=self._stdout)
    print(f"Step {step} of {total}: {title}", file=self._stdout)

  # === Content Output (stdout) ===

  def start_content_stream(self, agent: AgentDisplay | None = None) -> None:
    """Start streaming content."""
    # No setup needed for batch mode
    pass

  def stream_content(self, chunk: str, content_type: str = "text/plain") -> None:
    """Stream a content chunk to stdout.

    Args:
      chunk: Content chunk (may contain ANSI from LLM).
      content_type: MIME type of content.
    """
    print(chunk, file=self._stdout, end="", flush=True)

  def end_content_stream(self, total_length: int) -> None:
    """End streaming content.

    Args:
      total_length: Total content length.
    """
    print(file=self._stdout)  # Final newline

  def output_content(self, content: str, content_type: str = "text/plain") -> None:
    """Output content text directly (non-streaming).

    Args:
      content: Content text (may contain ANSI from LLM).
      content_type: MIME type of content.
    """
    self.start_content_stream()
    self.stream_content(content, content_type)
    self.end_content_stream(len(content))

  def output_thinking(self, text: str) -> None:
    """Output thinking text directly (non-streaming).

    Args:
      text: Thinking text.
    """
    self.start_thinking_stream()
    self.stream_thinking(text)
    self.end_thinking_stream(len(text))

  # === Command Output (stdout) ===

  def output_command_result(self, result: str) -> None:
    """Output command result.

    Args:
      result: Command output text.
    """
    print(result, file=self._stdout)

  # === Thinking Output (stderr) ===

  def start_thinking_stream(self, agent: AgentDisplay | None = None) -> None:
    """Start streaming thinking."""
    pass

  def stream_thinking(self, chunk: str) -> None:
    """Stream a thinking chunk to stderr.

    Args:
      chunk: Thinking chunk (may contain ANSI from LLM).
    """
    if self.show_thinking:
      print(chunk, file=self._stderr, end="", flush=True)

  def end_thinking_stream(self, total_length: int) -> None:
    """End streaming thinking.

    Args:
      total_length: Total thinking length.
    """
    if self.show_thinking:
      print(file=self._stderr)

  # === Tool Output (stderr) ===
  def output_tool_call(
    self, tool_name: str, args: dict[str, Any], agent: AgentDisplay | None = None
  ) -> None:
    """Output tool call information.

    Args:
      tool_name: Name of tool being called.
      args: Tool arguments (may be truncated for display).
      agent: The agent making this tool call, or None.
    """
    if not self.show_tool_calls:
      return
    args_str = format_tool_args(tool_name, args)
    agent_tag = f"[{agent.id}]" if agent else ""
    print(f"# Tool{agent_tag}: {tool_name}({args_str})", file=self._stderr)

  def output_tool_result(
    self, tool_name: str, success: bool, result: str, *, has_content: bool = False
  ) -> None:
    """Output tool result status.

    Args:
      tool_name: Name of tool.
      success: Whether tool succeeded.
      result: Result text or error message.
      has_content: Unused here (batch prints a fixed-length detail line;
        the rich ToolContentEvent renders via output_tool_content).
    """
    if not self.show_tool_calls:
      return
    status = "OK" if success else "FAIL"
    detail = result[:50] if result else ""
    if detail:
      print(f"# {status} {tool_name}: {detail}", file=self._stderr)
    else:
      print(f"# {status} {tool_name}", file=self._stderr)

  def output_tool_content(
    self,
    tool_name: str,
    operation: str,
    path: str,
    content: str | None,
    content_type: str,
    metadata: dict[str, Any],
  ) -> None:
    """Output tool content.

    Args:
      tool_name: Name of tool.
      operation: Operation type.
      path: File path.
      content: Content text (may be None for summary).
      content_type: MIME type of content.
      metadata: Additional metadata.
    """
    if not self.show_tool_calls:
      return
    print(f"# Tool content: {tool_name} {operation} {path} ({content_type})", file=self._stderr)
    if content is not None:
      print(content, file=self._stderr)

  # === Stats Output (stderr) ===

  def output_stats(
    self,
    duration_ms: int,
    prompt_tokens: int,
    eval_tokens: int,
    usage_limits: dict[str, object] | None = None,
    agent: AgentDisplay | None = None,
    context_estimate: int | None = None,
    context_max_tokens: int | None = None,
    context_target_tokens: int | None = None,
  ) -> None:
    """Output turn statistics.

    Args:
      duration_ms: Duration in milliseconds.
      prompt_tokens: Number of prompt tokens.
      eval_tokens: Number of evaluation tokens.
      usage_limits: Optional backend API usage limits.
      agent: The agent that produced this turn, or None.
      context_estimate: Calibrated estimate of the next backend call's
        pre-compaction context size (tokens), or None when unavailable.
      context_max_tokens: The context soft cap, or None when context
        management is off.
      context_target_tokens: The trim target (unused in batch mode — the
        plain-text line has no marker to place).
    """
    if not self.show_stats:
      return
    duration_s = duration_ms / 1000.0
    if context_max_tokens and context_estimate is not None:
      pct = context_estimate / context_max_tokens
      parts = [
        f"{duration_s:.1f}s",
        f"ctx {context_estimate / 1000:.1f}K/{context_max_tokens / 1000:.0f}K ({pct:.0%})",
      ]
    else:
      total = prompt_tokens + eval_tokens
      parts = [f"{duration_s:.1f}s", f"{total} tokens"]
    if agent:
      parts.insert(0, agent.id)
    if usage_limits:
      session = usage_limits.get("session")
      if isinstance(session, dict) and isinstance(session.get("usage"), int | float):
        parts.append(f"session {session['usage']:.0%}")
      weekly = usage_limits.get("weekly")
      if isinstance(weekly, dict) and isinstance(weekly.get("usage"), int | float):
        parts.append(f"weekly {weekly['usage']:.0%}")
    print(f"# Stats: {', '.join(parts)}", file=self._stderr)

  def output_context_overflow(
    self,
    dropped_count: int,
    estimated_tokens: int,
    max_tokens: int,
    message_count: int,
    first_remaining: str | None = None,
    target_tokens: int | None = None,
    stages: list[dict[str, Any]] | None = None,
    sent_count: int | None = None,
    remaining_estimated_tokens: int | None = None,
    run_id: str | None = None,
    floor_tokens: int | None = None,
    target_clamped: bool = False,
  ) -> None:
    """Output a context compaction notice (overflow compaction fired).

    Diagnostic channel (stderr) — always printed, independent of the
    show_* flags, since compaction alters what the model sees.

    Args:
      dropped_count: Number of messages newly flagged by this compaction
        run (stored-based). Cutoff-stage count only; with stage data the
        headline shows the all-stage total instead.
      estimated_tokens: Estimated token count that triggered the overflow.
      max_tokens: The configured soft cap (``context.max_tokens``).
      message_count: Number of STORED messages after the pipeline.
      first_remaining: One-line summary of the first non-protected message
        after compaction (where retained history starts), or None.
      target_tokens: The trim TARGET (``max_tokens *
        context.compact_ratio``), or None when the event carries no target
        (pre-hysteresis records).
      stages: Per-stage impact dicts ({name, messages, tokens}), non-zero
        stages only — or None/[] for old events.
      sent_count: Messages in the submitted view after the pipeline, or
        None for old events.
      remaining_estimated_tokens: ACHIEVED post-pipeline view estimate, or
        None for old events.
      run_id: This compaction run's id, or None for old events.
      floor_tokens: Calibrated estimate of the PROTECTED VIEW, or None.
      target_clamped: True when the effective cutoff target was raised to
        the floor (protected content alone exceeds the ratio target).
    """
    del run_id  # batch stays minimal; the run id lives in flags/stages
    # ``dropped_count`` covers ONLY the cutoff stage; with stage data the
    # headline reports the ALL-stage total ("Trimmed") — prune/stub stages
    # flag/stub rather than remove. Old events keep the legacy rendering.
    headline_count = sum(stage.get("messages", 0) for stage in stages) if stages else dropped_count
    headline_verb = "trimmed" if stages else "dropped"
    suffix = f"; history starts at: {first_remaining}" if first_remaining else ""
    if stages:
      total_tokens = sum(stage.get("tokens", 0) for stage in stages)
      names = ", ".join(str(stage.get("name", "?")) for stage in stages)
      suffix += f"; stages {names} freed ≈{total_tokens / 1000:.1f}K"
      if remaining_estimated_tokens is not None:
        suffix += f"; ≈{remaining_estimated_tokens / 1000:.1f}K remain"
        if sent_count is not None:
          suffix += f" ({message_count} stored / {sent_count} sent)"
    # Floor clamp: protected content alone outweighs the ratio target —
    # the cutoff aimed at the floor instead.
    if target_clamped and floor_tokens is not None:
      suffix += f"; target raised to floor ≈{floor_tokens / 1000:.1f}K"
    # Hysteresis detail: only when the achieved value is absent (old
    # events) and the trim went deeper than the cap (ratio < 1.0).
    if (
      remaining_estimated_tokens is None
      and target_tokens is not None
      and target_tokens < max_tokens
    ):
      suffix += f"; trimmed to ≈{target_tokens:,}"
    print(
      f"# Context compacted: {headline_verb} {headline_count} message(s) "
      f"({estimated_tokens:,} > {max_tokens:,} tokens); "
      f"{message_count} messages remain{suffix}",
      file=self._stderr,
    )

  def output_hook_applied(self, contributions: list[dict[str, Any]]) -> None:
    """Output a pipeline-hook contributions notice (HookAppliedEvent fired).

    Diagnostic channel (stderr) — always printed, independent of the
    show_* flags, since hook contributions alter what the model sees
    (same rationale as :meth:`output_context_overflow`).

    Args:
      contributions: The FULL per-item audit list from the event — each
        dict carries ``plugin``, ``content``, ``role``, ``ephemeral``
        (True → view-only block for this turn's submission; absent/False
        → stored addendum merged into the user's message) and ``outcome``
        ("allowed" | "skipped" | "dropped"); rejected items stay in the
        list but never reach the model.
    """
    # One summary segment per contribution, preserving audit order.
    parts = []
    for item in contributions:
      plugin = str(item.get("plugin", "?"))
      ephemeral = bool(item.get("ephemeral"))
      outcome = str(item.get("outcome", "?"))
      lifetime = "ephemeral" if ephemeral else "stored"
      parts.append(f"{plugin} +1 {lifetime} ({outcome})")
    print(f"# Hooks: {', '.join(parts)}", file=self._stderr)

  # === Error Output (stderr) ===

  def output_error(self, error: Exception, include_traceback: bool = False) -> None:
    """Output error message.

    Args:
      error: Exception that occurred.
      include_traceback: Whether to include traceback (ignored in batch mode).
    """
    error_type = type(error).__name__
    print(f"Error [{error_type}]: {error}", file=self._stderr)
