"""Pipeline hook implementations for the demo plugin.

Demonstrates the plugin-author surface of Yoker's pipeline hooks (0.14.0):

- ``TurnCounterHook`` — observation-only: logs the prompt in
  ``on_user_message`` (returning ``None``, the no-contribution path) and
  the response length in ``on_turn_end``. Deliberately has NO ``close``
  method: the harness dispatches optional methods via ``getattr`` guards,
  so a hook may implement only what it needs.
- ``AddendumDemoHook`` — opt-in contributions (both lifetimes): returns a
  STORED addendum (appended to the user's message) and, behind a second
  flag, an EPHEMERAL view-only block. Both carry clearly identifiable
  ``<demo-...>`` markers so real usage cannot confuse them with genuine
  conversation content.

Factories are registered in ``__YOKER_MANIFEST__`` (``hooks=[...]``), are
called once per agent construction with the agent's ``Config``, and may
return ``None`` to opt out (the factory/opt-out pattern). All hook
methods are stateless and fail-safe: no per-turn accumulation, and the
harness isolates a raising hook per turn anyway.
"""

from typing import Any

from structlog import get_logger

from .tools import DemoPluginConfig

logger = get_logger(__name__)

_STORED_TEMPLATE = (
  "<demo-addendum>\n"
  "Demo block injected by yoker_plugin_demo's AddendumDemoHook (stored "
  "addendum: this text was appended to your message and WILL be kept in "
  "conversation history). It exists purely to demonstrate the "
  "pipeline-hook mechanism.\n"
  "</demo-addendum>"
)
_EPHEMERAL_TEMPLATE = (
  "<demo-ephemeral>\n"
  "Demo block injected by yoker_plugin_demo's AddendumDemoHook "
  "(ephemeral: submitted with this turn's request only, NEVER stored in "
  "conversation history).\n"
  "</demo-ephemeral>"
)


class TurnCounterHook:
  """Observation-only hook: logs prompts and response lengths.

  Satisfies the ``PipelineHook`` protocol's required method only:
  ``on_user_message`` returns ``None`` (contributes nothing — the
  no-contribution path), ``on_turn_end`` logs the response length. No
  ``close``: the harness's ``getattr`` guard simply skips it.
  """

  def on_user_message(self, agent: Any, message: str) -> list[dict[str, str]] | None:
    """Log the incoming prompt; contribute nothing."""
    logger.info(
      "demo_hook_prompt",
      prompt_chars=len(message),
      kind="TurnCounterHook",
    )
    return None

  def on_turn_end(self, agent: Any, content: str) -> None:
    """Log the finished response's length (observation only)."""
    logger.info("demo_hook_response", response_chars=len(content), kind="TurnCounterHook")


class AddendumDemoHook:
  """Opt-in demo contributions: a stored addendum + an ephemeral block.

  Both flags come from the plugin's typed config
  (``[tools.yoker_plugin_demo] demo_addendum / demo_ephemeral``) — the
  factory returns ``None`` unless at least one is set, so a
  default-config turn has no demo hook at all.
  """

  def __init__(self, config: DemoPluginConfig) -> None:
    self.demo_addendum = bool(config.demo_addendum)
    self.demo_ephemeral = bool(config.demo_ephemeral)

  def on_user_message(self, agent: Any, message: str) -> list[dict[str, Any]] | None:
    """Return the enabled contributions (stored first, then ephemeral).

    Stateless: the items are rebuilt per call — safe on every turn.
    """
    items: list[dict[str, Any]] = []
    if self.demo_addendum:
      items.append({"role": "user", "content": _STORED_TEMPLATE})
    if self.demo_ephemeral:
      items.append({"role": "user", "ephemeral": True, "content": _EPHEMERAL_TEMPLATE})
    return items or None


def _read_demo_config(config: Any) -> DemoPluginConfig:
  """Navigate ``config.tools.yoker_plugin_demo`` with fail-safe defaults.

  Hook factories receive the agent's full ``Config``. The augmented
  schema exposes the plugin's typed config under ``config.tools.<pkg>``
  when the plugin declares ``config_class``; on a plain ``Config()``
  (no bootstrap augmentation) the attribute is simply missing — fall
  back to defaults (both flags off → the factory opts out).
  """
  tools_section = getattr(config, "tools", None)
  plugin_config = getattr(tools_section, "yoker_plugin_demo", None)
  if isinstance(plugin_config, DemoPluginConfig):
    return plugin_config
  return DemoPluginConfig()


def make_turn_counter_hook(config: Any) -> TurnCounterHook:
  """Manifest hook factory: the observation hook is harmless — always on."""
  return TurnCounterHook()


def make_addendum_hook(config: Any) -> AddendumDemoHook | None:
  """Manifest hook factory: only installed when a demo flag is enabled."""
  demo_config = _read_demo_config(config)
  if demo_config.demo_addendum or demo_config.demo_ephemeral:
    return AddendumDemoHook(demo_config)
  return None


__all__ = [
  "AddendumDemoHook",
  "TurnCounterHook",
  "make_addendum_hook",
  "make_turn_counter_hook",
]
