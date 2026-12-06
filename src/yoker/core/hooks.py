"""Plugin pipeline hooks: typed observation/contribution to the turn pipeline."""

import asyncio
from typing import TYPE_CHECKING, Any, Protocol

from structlog import get_logger

if TYPE_CHECKING:
  from yoker.core import Agent

logger = get_logger(__name__)

# Roles allowed in contributions. A "tool" role would be an orphaned tool result
# (no matching tool_call — some backends reject the request); "assistant" could
# carry dangling tool_calls. Only "user"/"system" are safe to append. ("user" is
# the established choice — the framework's skill-discovery block is a user message.)
# CAVEAT for ephemeral "system" blocks: they are appended at the view END,
# AFTER the primary system prompt — some backends/chat templates only render the
# first system message or mishandle trailing ones. Plugins targeting wide backend
# compatibility should prefer role "user" for ephemeral blocks; "system" is
# allowed (owner-approved v1 surface) but backend behavior must be verified per
# target.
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


def _validate_contribution(item: Any) -> str | None:
  """Return a failure reason when ``item`` is not a valid contribution.

  Rules (fail-safe — one invalid item drops the hook's whole contribution):
  - must be a dict
  - ``role`` must be in :data:`CONTRIBUTION_ROLES`
  - ``content`` must be a non-empty string
  - must not carry a ``tool_calls`` key (orphaned tool calls)
  - stored contributions (``ephemeral`` falsy) must have role "user"
  """
  if not isinstance(item, dict):
    return "contribution is not a dict"
  role = item.get("role")
  if role not in CONTRIBUTION_ROLES:
    return f"role {role!r} not in {{'user', 'system'}}"
  content = item.get("content")
  if not isinstance(content, str) or not content:
    return "content must be a non-empty string"
  if "tool_calls" in item:
    return "contribution must not carry tool_calls"
  if not item.get("ephemeral") and role != "user":
    return "stored contribution requires role 'user'"
  return None


async def collect_hook_contributions(agent: Any, message: str) -> list[dict[str, Any]]:
  """Call every hook's on_user_message; validate + tag + concatenate.

  Tagging source: the agent carries hooks as (source, hook) PAIRS —
  ``agent._pipeline_hooks`` is ``list[tuple[str, Any]]`` where ``source`` is
  the plugin package name from ``PluginComponents.source``. Each returned
  dict is tagged ``plugin=<source>`` — the gate reads that tag to check
  ``config.plugins.hooks.auto_approve``. Per-hook failures are isolated
  (log + skip hook). Validation: dict with role in CONTRIBUTION_ROLES,
  non-empty str content, no ``tool_calls`` key; stored contributions
  (ephemeral falsy) must have role "user". One invalid item drops that hook's
  whole contribution (fail-safe).
  """
  contributions: list[dict[str, Any]] = []
  for source, hook in getattr(agent, "_pipeline_hooks", None) or []:
    method = getattr(hook, "on_user_message", None)
    if method is None:
      logger.warning("pipeline_hook_missing_method", plugin=source, method="on_user_message")
      continue
    try:
      result = (
        await method(agent, message)
        if asyncio.iscoroutinefunction(method)
        else method(agent, message)
      )
    except Exception as e:
      logger.warning("pipeline_hook_error", plugin=source, error=str(e))
      continue
    if result is None:
      continue
    if not isinstance(result, list):
      logger.warning("pipeline_hook_invalid_return", plugin=source)
      continue
    tagged: list[dict[str, Any]] = []
    invalid: str | None = None
    for item in result:
      invalid = _validate_contribution(item)
      if invalid is not None:
        break
      contribution = dict(item)
      contribution["plugin"] = source
      tagged.append(contribution)
    if invalid is not None:
      logger.warning("pipeline_hook_invalid_contribution", plugin=source, error=invalid)
      continue
    contributions.extend(tagged)
  return contributions


def _contribution_lifetime(contribution: dict[str, Any]) -> str:
  """Return the contribution's lifetime label: "stored" or "ephemeral"."""
  return "ephemeral" if contribution.get("ephemeral") else "stored"


async def apply_contribution_gate(
  agent: Any, contributions: list[dict]
) -> tuple[list[dict], list[dict]]:
  """Approval gate. Per contribution:
  - plugin in ``config.plugins.hooks.auto_approve`` → outcome "allowed"
  - approval handler present → interactive allow/skip → "allowed" | "skipped"
  - no handler (batch / non-interactive) → "dropped" (fail-safe)
  Returns ``(contributions, approved)`` — the FULL list with per-item
  outcomes recorded on each dict, PLUS the approved subset ready to apply.
  The full list is what HookAppliedEvent carries: skipped/dropped entries are
  audit data — the event fires even when everything was rejected. Gate errors
  are isolated (treat as "dropped").
  """
  try:
    auto_approve = tuple(agent.config.plugins.hooks.auto_approve)
  except (AttributeError, TypeError):
    # Malformed/missing config path → nothing is auto-approved (fail-safe:
    # untrusted by default).
    auto_approve = ()
  handler = getattr(agent, "_approval_handler", None)
  approved: list[dict] = []
  for contribution in contributions:
    outcome = "dropped"
    try:
      plugin = contribution["plugin"]
      lifetime = _contribution_lifetime(contribution)
      if plugin in auto_approve:
        outcome = "allowed"
      elif handler is not None:
        label = f"pipeline hook {plugin} ({lifetime})"
        preview = f"plugin: {plugin}\nlifetime: {lifetime}\n\n{contribution['content']}"
        outcome = "allowed" if bool(await handler(label, preview, "hook")) else "skipped"
    except Exception as e:
      logger.warning("pipeline_hook_gate_error", plugin=contribution.get("plugin"), error=str(e))
      outcome = "dropped"
    contribution["outcome"] = outcome
    if outcome == "allowed":
      approved.append(contribution)
  return contributions, approved


def merge_stored_contributions(message: str, approved: list[dict]) -> str:
  """merged = raw_message + "\\n\\n" + each approved stored content, in
  contribution order. The raw message is always a byte-exact prefix."""
  if not approved:
    return message
  parts: list[str] = [message]
  parts.extend(contribution["content"] for contribution in approved)
  return "\n\n".join(parts)


async def emit_turn_end_hooks(agent: Any, content: str) -> None:
  """Optional-method dispatch of on_turn_end; per-hook fail-safe.

  Called on the normal-completion exit path of the processing loop (not on
  abort/timeout). Hooks without an ``on_turn_end`` method are silently
  skipped (optional method, dispatched via ``getattr``); a raising hook is
  isolated — logged, never propagated.
  """
  for source, hook in getattr(agent, "_pipeline_hooks", None) or []:
    method = getattr(hook, "on_turn_end", None)
    if method is None:
      continue
    try:
      if asyncio.iscoroutinefunction(method):
        await method(agent, content)
      else:
        method(agent, content)
    except Exception as e:
      logger.warning("pipeline_hook_error", plugin=source, method="on_turn_end", error=str(e))


__all__ = [
  "CONTRIBUTION_ROLES",
  "PipelineHook",
  "apply_contribution_gate",
  "collect_hook_contributions",
  "emit_turn_end_hooks",
  "merge_stored_contributions",
]
