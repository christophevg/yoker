"""Tests for plugin pipeline hooks (PH.1 — pure-function level).

Covers :mod:`yoker.core.hooks` plus the plugin/config plumbing introduced
with it (manifest field, loader collection, `HooksConfig`):

1. Contribution validation (fail-safe: one invalid item drops the whole
   hook's contribution; §6.8: role="tool", stored+role="system",
   non-list return).
2. Approval-gate outcomes at the logic level (§6.6): auto_approve → allowed
   (no handler call), handler True/False → allowed/skipped, no handler →
   dropped, gate error → dropped; the gate applies to ephemeral contributions
   too; the gate returns the FULL list with outcomes plus the approved subset.
3. Merge prefix invariant (§6.3): the raw message is a byte-exact prefix;
   approved stored contents join with "\\n\\n" in contribution order.
4. Turn-end optional-method dispatch (§4.6.5 shape) with per-hook fail-safe.

No real Agent is constructed — fake agents carry `_pipeline_hooks`,
`_approval_handler`, and a real `Config` (so the config plumbing is exercised
end to end at the pure-function level).
"""

import sys
from types import ModuleType, SimpleNamespace
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

from yoker.config import Config, HooksConfig, PluginsConfig
from yoker.core.hooks import (
  CONTRIBUTION_ROLES,
  apply_contribution_gate,
  collect_hook_contributions,
  emit_turn_end_hooks,
  merge_stored_contributions,
)
from yoker.plugins.loader import PluginComponents, load_plugin
from yoker.plugins.manifest import PluginManifest


def _stored(content: str, plugin: str = "p") -> dict:
  """Build a stored-addendum contribution (role user, no ephemeral)."""
  return {"role": "user", "content": content, "plugin": plugin}


class _FakeAgent:
  """Minimal agent stand-in: hooks pairs, approval handler, real config."""

  def __init__(self, hooks=None, handler=None, auto_approve=()):
    self._pipeline_hooks = list(hooks) if hooks is not None else []
    self._approval_handler = handler
    self.config = Config(plugins=PluginsConfig(hooks=HooksConfig(auto_approve=tuple(auto_approve))))


class _FakeHook:
  """PipelineHook stand-in returning a fixed contribution list."""

  def __init__(self, result=None):
    self.result = result
    self.user_messages = []
    self.turn_ends = []

  async def on_user_message(self, agent, message):
    self.user_messages.append(message)
    return self.result

  async def on_turn_end(self, agent, content):
    self.turn_ends.append(content)


class _ObservationOnlyHook:
  """Hook without on_turn_end — the optional-method dispatch case."""

  async def on_user_message(self, agent, message):
    return None


class _RaisingHook:
  async def on_user_message(self, agent, message):
    raise RuntimeError("boom")


class _MissingMethodHook:
  """Hook with no on_user_message at all — skipped via getattr-guard."""


class _SyncHook:
  """Hook with a SYNC on_user_message (dispatch supports both, tool_args_hook)."""

  def on_user_message(self, agent, message):
    return [{"role": "user", "content": "sync-contribution"}]


class _FakeApprovalHandler:
  """Records (label, preview, kind) calls; returns or raises ``result``."""

  def __init__(self, result=True):
    self.result = result
    self.calls = []

  async def __call__(self, label, preview, kind="file"):
    self.calls.append((label, preview, kind))
    if isinstance(self.result, Exception):
      raise self.result
    return self.result


class TestContributionValidation:
  """collect_hook_contributions: validation, tagging, fail-safe skips."""

  async def test_role_tool_dropped_with_warning(self):
    agent = _FakeAgent(hooks=[("bad_plugin", _FakeHook([{"role": "tool", "content": "x"}]))])
    with patch("yoker.core.hooks.logger") as mock_logger:
      result = await collect_hook_contributions(agent, "hello")
    assert result == []
    assert any(
      call.args[0] == "pipeline_hook_invalid_contribution"
      for call in mock_logger.warning.call_args_list
    )

  async def test_stored_system_role_dropped(self):
    # Stored contributions (no ephemeral) must have role "user".
    agent = _FakeAgent(hooks=[("p", _FakeHook([{"role": "system", "content": "x"}]))])
    with patch("yoker.core.hooks.logger") as mock_logger:
      result = await collect_hook_contributions(agent, "hello")
    assert result == []
    assert any(
      call.args[0] == "pipeline_hook_invalid_contribution"
      for call in mock_logger.warning.call_args_list
    )

  async def test_ephemeral_system_role_allowed(self):
    # Ephemeral contributions may be "user" OR "system".
    agent = _FakeAgent(
      hooks=[("p", _FakeHook([{"role": "system", "content": "x", "ephemeral": True}]))]
    )
    result = await collect_hook_contributions(agent, "hello")
    assert result == [{"role": "system", "content": "x", "ephemeral": True, "plugin": "p"}]

  async def test_non_list_return_dropped(self):
    agent = _FakeAgent(hooks=[("p", _FakeHook("not-a-list"))])
    with patch("yoker.core.hooks.logger") as mock_logger:
      result = await collect_hook_contributions(agent, "hello")
    assert result == []
    assert any(
      call.args[0] == "pipeline_hook_invalid_return" for call in mock_logger.warning.call_args_list
    )

  async def test_one_invalid_item_drops_whole_contribution(self):
    # Fail-safe: the valid first item is dropped together with the invalid one.
    agent = _FakeAgent(
      hooks=[("p", _FakeHook([_stored("good"), {"role": "tool", "content": "bad"}]))]
    )
    with patch("yoker.core.hooks.logger") as mock_logger:
      result = await collect_hook_contributions(agent, "hello")
    assert result == []
    assert any(
      call.args[0] == "pipeline_hook_invalid_contribution"
      for call in mock_logger.warning.call_args_list
    )

  async def test_empty_content_dropped(self):
    agent = _FakeAgent(hooks=[("p", _FakeHook([{"role": "user", "content": ""}]))])
    with patch("yoker.core.hooks.logger"):
      assert await collect_hook_contributions(agent, "hello") == []

  async def test_non_string_content_dropped(self):
    agent = _FakeAgent(hooks=[("p", _FakeHook([{"role": "user", "content": 42}]))])
    with patch("yoker.core.hooks.logger"):
      assert await collect_hook_contributions(agent, "hello") == []

  async def test_non_dict_item_dropped(self):
    agent = _FakeAgent(hooks=[("p", _FakeHook(["not-a-dict"]))])
    with patch("yoker.core.hooks.logger"):
      assert await collect_hook_contributions(agent, "hello") == []

  async def test_tool_calls_key_dropped(self):
    agent = _FakeHook([{"role": "user", "content": "x", "tool_calls": []}])
    fake = _FakeAgent(hooks=[("p", agent)])
    with patch("yoker.core.hooks.logger"):
      assert await collect_hook_contributions(fake, "hello") == []

  async def test_none_return_no_contribution(self):
    agent = _FakeAgent(hooks=[("p", _FakeHook(None))])
    with patch("yoker.core.hooks.logger") as mock_logger:
      assert await collect_hook_contributions(agent, "hello") == []
    mock_logger.warning.assert_not_called()

  async def test_empty_list_no_contribution(self):
    agent = _FakeAgent(hooks=[("p", _FakeHook([]))])
    with patch("yoker.core.hooks.logger") as mock_logger:
      assert await collect_hook_contributions(agent, "hello") == []
    mock_logger.warning.assert_not_called()

  async def test_valid_contributions_tagged_with_plugin(self):
    hook = _FakeHook(
      [
        {"role": "user", "content": "A"},
        {"role": "system", "content": "B", "ephemeral": True},
      ]
    )
    agent = _FakeAgent(hooks=[("my_plugin", hook)])
    result = await collect_hook_contributions(agent, "hello")
    assert result == [
      {"role": "user", "content": "A", "plugin": "my_plugin"},
      {"role": "system", "content": "B", "ephemeral": True, "plugin": "my_plugin"},
    ]
    # The hook received the RAW user message.
    assert hook.user_messages == ["hello"]

  async def test_missing_method_skipped_with_warning(self):
    good = _FakeHook([_stored("good")])
    agent = _FakeAgent(hooks=[("silent", _MissingMethodHook()), ("p", good)])
    with patch("yoker.core.hooks.logger") as mock_logger:
      result = await collect_hook_contributions(agent, "hello")
    assert result == [_stored("good", "p")]
    assert any(
      call.args[0] == "pipeline_hook_missing_method" for call in mock_logger.warning.call_args_list
    )

  async def test_raising_hook_skipped_with_warning(self):
    good = _FakeHook([_stored("good")])
    agent = _FakeAgent(hooks=[("boom", _RaisingHook()), ("p", good)])
    with patch("yoker.core.hooks.logger") as mock_logger:
      result = await collect_hook_contributions(agent, "hello")
    assert result == [_stored("good", "p")]
    assert any(call.args[0] == "pipeline_hook_error" for call in mock_logger.warning.call_args_list)

  async def test_multiple_hooks_concatenated_in_order(self):
    first = _FakeHook([_stored("one")])
    second = _FakeHook([_stored("two")])
    agent = _FakeAgent(hooks=[("a", first), ("b", second)])
    result = await collect_hook_contributions(agent, "hello")
    assert result == [_stored("one", "a"), _stored("two", "b")]

  async def test_sync_hook_supported(self):
    # Dispatch supports sync and async on_user_message (tool_args_hook contract).
    agent = _FakeAgent(hooks=[("p", _SyncHook())])
    result = await collect_hook_contributions(agent, "hello")
    assert result == [{"role": "user", "content": "sync-contribution", "plugin": "p"}]


class TestContributionGate:
  """apply_contribution_gate: trust matrix at the logic level (§6.6)."""

  async def test_auto_approve_allowed_without_handler_call(self):
    handler = _FakeApprovalHandler()
    agent = _FakeAgent(
      hooks=[("trusted", _FakeHook([_stored("X", "trusted")]))],
      handler=handler,
      auto_approve=("trusted",),
    )
    contributions = await collect_hook_contributions(agent, "hello")
    full, approved = await apply_contribution_gate(agent, contributions)
    assert [c["outcome"] for c in full] == ["allowed"]
    assert approved == full
    assert handler.calls == []  # auto-approved: no interactive confirmation

  async def test_untrusted_handler_true_allowed(self):
    handler = _FakeApprovalHandler(result=True)
    agent = _FakeAgent(hooks=[("p", _FakeHook([_stored("X")]))], handler=handler)
    contributions = await collect_hook_contributions(agent, "hello")
    full, approved = await apply_contribution_gate(agent, contributions)
    assert [c["outcome"] for c in full] == ["allowed"]
    assert len(approved) == 1

  async def test_untrusted_handler_false_skipped(self):
    handler = _FakeApprovalHandler(result=False)
    agent = _FakeAgent(hooks=[("p", _FakeHook([_stored("X")]))], handler=handler)
    contributions = await collect_hook_contributions(agent, "hello")
    full, approved = await apply_contribution_gate(agent, contributions)
    assert [c["outcome"] for c in full] == ["skipped"]
    assert approved == []

  async def test_untrusted_no_handler_dropped(self):
    # Batch / non-interactive: no human → no untrusted action (fail-safe).
    agent = _FakeAgent(hooks=[("p", _FakeHook([_stored("X")]))], handler=None)
    contributions = await collect_hook_contributions(agent, "hello")
    full, approved = await apply_contribution_gate(agent, contributions)
    assert [c["outcome"] for c in full] == ["dropped"]
    assert approved == []

  async def test_gate_error_dropped(self):
    handler = _FakeApprovalHandler(result=RuntimeError("approval exploded"))
    agent = _FakeAgent(hooks=[("p", _FakeHook([_stored("X")]))], handler=handler)
    contributions = await collect_hook_contributions(agent, "hello")
    with patch("yoker.core.hooks.logger") as mock_logger:
      full, approved = await apply_contribution_gate(agent, contributions)
    assert [c["outcome"] for c in full] == ["dropped"]
    assert approved == []
    assert any(
      call.args[0] == "pipeline_hook_gate_error" for call in mock_logger.warning.call_args_list
    )

  async def test_gate_applies_to_ephemeral_contributions(self):
    ephemeral = {"role": "user", "content": "E", "ephemeral": True}
    for handler, expected in ((_FakeApprovalHandler(False), "skipped"), (None, "dropped")):
      agent = _FakeAgent(hooks=[("p", _FakeHook([dict(ephemeral)]))], handler=handler)
      contributions = await collect_hook_contributions(agent, "hello")
      full, approved = await apply_contribution_gate(agent, contributions)
      assert [c["outcome"] for c in full] == [expected]
      assert approved == []

  async def test_gate_returns_full_list_with_outcomes_and_approved_subset(self):
    handler = _FakeApprovalHandler(result=False)
    agent = _FakeAgent(
      hooks=[
        ("trusted", _FakeHook([_stored("T", "trusted")])),
        ("p", _FakeHook([_stored("S")])),
      ],
      handler=handler,
      auto_approve=("trusted",),
    )
    contributions = await collect_hook_contributions(agent, "hello")
    assert len(contributions) == 2
    full, approved = await apply_contribution_gate(agent, contributions)
    # The full list is audit data: allowed AND skipped entries stay in it.
    assert [c["outcome"] for c in full] == ["allowed", "skipped"]
    assert approved == [dict(_stored("T", "trusted"), outcome="allowed")]

  async def test_handler_contract_label_preview_kind(self):
    """§4.9: kind="hook", label `pipeline hook <plugin> (<lifetime>)`,
    preview = plugin:/lifetime: summary line + the contribution content."""
    handler = _FakeApprovalHandler(result=True)
    agent = _FakeAgent(hooks=[("my_plugin", _FakeHook([_stored("CONTENT-BODY")]))], handler=handler)
    contributions = await collect_hook_contributions(agent, "hello")
    await apply_contribution_gate(agent, contributions)
    assert len(handler.calls) == 1
    label, preview, kind = handler.calls[0]
    assert kind == "hook"
    assert label == "pipeline hook my_plugin (stored)"
    assert preview.startswith("plugin: my_plugin\nlifetime: stored\n\n")
    assert "CONTENT-BODY" in preview

  async def test_handler_contract_ephemeral_lifetime(self):
    handler = _FakeApprovalHandler(result=True)
    ephemeral = {"role": "user", "content": "EPH", "ephemeral": True}
    agent = _FakeAgent(hooks=[("my_plugin", _FakeHook([ephemeral]))], handler=handler)
    contributions = await collect_hook_contributions(agent, "hello")
    await apply_contribution_gate(agent, contributions)
    label, preview, kind = handler.calls[0]
    assert label == "pipeline hook my_plugin (ephemeral)"
    assert "lifetime: ephemeral" in preview


class TestMergeStoredContributions:
  """merge_stored_contributions: the prefix invariant (§6.3)."""

  def test_empty_approved_returns_message_unchanged(self):
    assert merge_stored_contributions("hello", []) == "hello"

  def test_single_stored_merge(self):
    merged = merge_stored_contributions("hello", [{"content": "ADD"}])
    assert merged == "hello\n\nADD"

  def test_multiple_stored_in_order(self):
    merged = merge_stored_contributions("raw", [{"content": "A"}, {"content": "B"}])
    assert merged == "raw\n\nA\n\nB"

  def test_raw_is_byte_exact_prefix(self):
    raw = "räw méssäge\nwith lines"
    approved = [{"content": "<demo-addendum>x</demo-addendum>"}]
    merged = merge_stored_contributions(raw, approved)
    assert merged[: len(raw)] == raw
    assert merged[len(raw) :] == "\n\n<demo-addendum>x</demo-addendum>"


class TestEmitTurnEndHooks:
  """emit_turn_end_hooks: optional-method dispatch, per-hook fail-safe."""

  async def test_turn_end_receives_content(self):
    hook = _FakeHook()
    agent = _FakeAgent(hooks=[("p", hook)])
    await emit_turn_end_hooks(agent, "final answer")
    assert hook.turn_ends == ["final answer"]

  async def test_missing_on_turn_end_no_error(self):
    agent = _FakeAgent(hooks=[("p", _ObservationOnlyHook())])
    await emit_turn_end_hooks(agent, "final")  # silently skipped

  async def test_raising_on_turn_end_isolated(self):
    class _Boom:
      def on_turn_end(self, agent, content):
        raise RuntimeError("boom")

    good = _FakeHook()
    agent = _FakeAgent(hooks=[("bad", _Boom()), ("p", good)])
    with patch("yoker.core.hooks.logger") as mock_logger:
      await emit_turn_end_hooks(agent, "final")
    assert good.turn_ends == ["final"]
    assert any(call.args[0] == "pipeline_hook_error" for call in mock_logger.warning.call_args_list)


class TestCollectGatePipeline:
  """collect → gate → merge composed at the pure-function level (§6.5 shape)."""

  async def test_combined_flow_both_lifetimes(self):
    handler = _FakeApprovalHandler(result=False)
    agent = _FakeAgent(
      hooks=[
        (
          "mem",
          _FakeHook(
            [_stored("addendum", "mem"), {"role": "user", "content": "eph", "ephemeral": True}]
          ),
        )
      ],
      handler=handler,
    )
    contributions = await collect_hook_contributions(agent, "raw prompt")
    assert len(contributions) == 2
    full, approved = await apply_contribution_gate(agent, contributions)
    # Untrusted plugin, denied once → both contributions skipped (one prompt
    # per contribution; a real interactive flow asks per item).
    assert [c["outcome"] for c in full] == ["skipped", "skipped"]
    assert approved == []
    merged = merge_stored_contributions(
      "raw prompt", [c for c in approved if not c.get("ephemeral")]
    )
    assert merged == "raw prompt"  # nothing approved → byte-identical

  async def test_combined_flow_trusted_stored(self):
    agent = _FakeAgent(
      hooks=[("mem", _FakeHook([_stored("remember this", "mem")]))],
      auto_approve=("mem",),
    )
    message = "raw prompt"
    contributions = await collect_hook_contributions(agent, message)
    _, approved = await apply_contribution_gate(agent, contributions)
    merged = merge_stored_contributions(message, [c for c in approved if not c.get("ephemeral")])
    assert merged == "raw prompt\n\nremember this"
    assert merged.startswith(message)


class TestConfigAndLoaderPlumbing:
  """HooksConfig / PluginsConfig.hooks / manifest field / loader collection."""

  def test_contribution_roles_value(self):
    assert CONTRIBUTION_ROLES == frozenset({"user", "system"})

  def test_hooks_config_defaults(self):
    config = Config()
    assert config.plugins.hooks.auto_approve == ()

  def test_plugins_config_hooks_field(self):
    plugins = PluginsConfig(hooks=HooksConfig(auto_approve=("yoker_memory",)))
    assert plugins.hooks.auto_approve == ("yoker_memory",)
    assert PluginsConfig().hooks.auto_approve == ()

  def test_manifest_hooks_default_factory(self):
    first, second = PluginManifest(), PluginManifest()
    assert first.hooks == []
    assert first.hooks is not second.hooks  # fresh list per instance

  def test_plugin_components_hooks_default(self):
    components = PluginComponents(tools=[], skills=[], agents=[], source="x")
    assert components.hooks == []

  def test_load_plugin_collects_hooks(self):
    def make_hook(config):
      return None

    manifest = PluginManifest(hooks=[make_hook])
    module = ModuleType("test_hooks_pkg")
    module.__YOKER_MANIFEST__ = manifest
    with patch.dict(sys.modules, {"test_hooks_pkg": module}):
      plugin = load_plugin("test_hooks_pkg")
    assert plugin.source == "test_hooks_pkg"
    assert plugin.hooks == [make_hook]

  def test_load_plugin_legacy_manifest_without_hooks(self):
    # Older manifests (or plain namespaces) without a hooks attribute.
    manifest = SimpleNamespace(tools=[], skills=[], agents=[])
    module = ModuleType("test_legacy_pkg")
    module.__YOKER_MANIFEST__ = manifest
    with patch.dict(sys.modules, {"test_legacy_pkg": module}):
      plugin = load_plugin("test_legacy_pkg")
    assert plugin.hooks == []

  def test_load_plugin_logs_hooks_count(self):
    def make_hook(config):
      return None

    manifest = PluginManifest(hooks=[make_hook])
    module = ModuleType("test_hooks_log_pkg")
    module.__YOKER_MANIFEST__ = manifest
    with (
      patch.dict(sys.modules, {"test_hooks_log_pkg": module}),
      patch("yoker.plugins.loader.logger") as mock_logger,
    ):
      load_plugin("test_hooks_log_pkg")
    call = next(c for c in mock_logger.info.call_args_list if c.args[0] == "plugin_loaded")
    assert call.kwargs["hooks"] == 1

  def test_pipeline_hook_reexported_from_plugins(self):
    import yoker.plugins
    from yoker.core.hooks import PipelineHook

    assert yoker.plugins.PipelineHook is PipelineHook
    assert "PipelineHook" in yoker.plugins.__all__

  def test_plugins_module_getattr_unknown_raises(self):
    import yoker.plugins

    with pytest.raises(AttributeError):
      _ = yoker.plugins.definitely_not_an_attribute


class _RecordingFactory:
  """Factory stand-in for §6.2: records calls, returns a configured result."""

  def __init__(self, result=None, exc=None):
    self.result = result
    self.exc = exc
    self.calls = []

  def __call__(self, config):
    self.calls.append(config)
    if self.exc is not None:
      raise self.exc
    return self.result


class _ClosableHook:
  """Hook with an optional close(): records invocations, optionally raises."""

  def __init__(self, exc=None):
    self.exc = exc
    self.closed = 0

  async def close(self):
    self.closed += 1
    if self.exc is not None:
      raise self.exc


class _CloselessHook:
  """Hook without close() — the optional-method skip case."""


def _plugin(hooks=(), tools=(), skills=(), agents=(), source="hooky"):
  """PluginComponents stand-in for Agent.__init__ consumption."""
  return PluginComponents(
    tools=list(tools), skills=list(skills), agents=list(agents), source=source, hooks=list(hooks)
  )


# Requires a real Agent construction — deferred import (pulls the full stack).
from yoker.core import Agent  # noqa: E402
from yoker.core.thinking import ThinkingMode  # noqa: E402

_AGENT_KWARGS = {
  "thinking_mode": ThinkingMode.OFF,
  "parse_cli_args": False,
  "console_logging": False,
  "backend": MagicMock(),
}


class _AgentFactory:
  """Build real agents with a patched load_plugins returning our plugins."""

  @staticmethod
  def build(config, plugins):
    with patch("yoker.core.load_plugins", create=True, return_value=iter(plugins)):
      return Agent(config=config, **_AGENT_KWARGS)


@pytest.fixture()
def agent_config(tmp_path):
  """Config shaped for Agent.__init__ (mirrors test_tool_args_hook.py)."""
  config = Config()
  config.enabled = True
  config.tools = MagicMock()
  config.skills = MagicMock()
  config.plugins.enabled = True
  config.plugins.trusted = {"hooky": True}
  config.agents.directories = (str(tmp_path),)
  config.agents.namespaces = ()
  config.backend.provider = "ollama"
  config.backend.ollama.base_url = "http://localhost:11434"
  config.backend.ollama.model = "test-model"
  config.permissions.filesystem_paths = ()
  config.tools.allowed_commands = ()
  return config


@pytest.fixture()
def seam_agent_config(agent_config, tmp_path):
  """agent_config with the seam test plugins pre-approved for injection
  (fresh=True agents carry no interactive approval handler, so untrusted
  plugins would be dropped by the fail-safe gate)."""
  agent_config.plugins.hooks.auto_approve = ("hooky", "yoker_memory", "p", "plugin_a", "plugin_b")
  return agent_config


class TestAgentHookWiring:
  """§6.2: Agent.__init__ collects hooks via manifest factories."""

  def test_factory_called_once_per_agent_with_config(self, agent_config) -> None:
    factory = _RecordingFactory(result=_ClosableHook())
    agent = _AgentFactory.build(agent_config, [_plugin([factory])])
    assert factory.calls == [agent.config]  # one call, agent's config
    assert isinstance(agent.config, Config)

  def test_stores_source_hook_pairs(self, agent_config) -> None:
    hook = _ClosableHook()
    factory = _RecordingFactory(result=hook)
    agent = _AgentFactory.build(agent_config, [_plugin([factory])])
    assert agent._pipeline_hooks == [("hooky", hook)]

  def test_factory_none_opts_out(self, agent_config) -> None:
    factory = _RecordingFactory(result=None)
    agent = _AgentFactory.build(agent_config, [_plugin([factory])])
    assert agent._pipeline_hooks == []
    assert agent._turn_augmentation is None

  def test_raising_factory_skipped_with_warning(self, agent_config) -> None:
    failing = _RecordingFactory(exc=RuntimeError("boom"))
    working = _RecordingFactory(result=_ClosableHook())
    agent = _AgentFactory.build(agent_config, [_plugin([failing, working])])
    assert agent._pipeline_hooks == [("hooky", working.result)]
    with patch("yoker.core.logger") as mock_logger:
      agent2 = _AgentFactory.build(agent_config, [_plugin([failing])])
    assert agent2._pipeline_hooks == []
    assert any(
      c.args[0] == "pipeline_hook_factory_failed" and c.kwargs.get("plugin") == "hooky"
      for c in mock_logger.warning.call_args_list
    )

  def test_count_logged_when_hooks_loaded(self, agent_config) -> None:
    config = Config()
    config.enabled = True
    config.tools = MagicMock()
    config.skills = MagicMock()
    plugins = [
      _plugin([_RecordingFactory(result=_ClosableHook())], source="a"),
      _plugin([_RecordingFactory(result=_ClosableHook()), _RecordingFactory(None)], source="b"),
    ]
    with (
      patch("yoker.core.load_plugins", create=True, return_value=iter(plugins)),
      patch("yoker.core.logger") as mock_logger,
    ):
      Agent(config=config, **_AGENT_KWARGS)
    assert any(
      c.args[0] == "pipeline_hooks_loaded" and c.kwargs.get("count") == 2
      for c in mock_logger.info.call_args_list
    )

  def test_zero_hooks_no_warning(self, agent_config) -> None:
    with (
      patch("yoker.core.load_plugins", create=True, return_value=iter([])),
      patch("yoker.core.logger") as mock_logger,
    ):
      agent = Agent(config=agent_config, **_AGENT_KWARGS)
    assert agent._pipeline_hooks == []
    assert agent._turn_augmentation is None
    assert not any(c.args[0] == "pipeline_hooks_loaded" for c in mock_logger.info.call_args_list)
    assert not any(
      c.args[0] == "pipeline_hook_factory_failed" for c in mock_logger.warning.call_args_list
    )

  def test_multiple_plugins_hooks_concatenated(self, agent_config) -> None:
    h1, h2 = _ClosableHook(), _ClosableHook()
    plugins = [
      _plugin([_RecordingFactory(result=h1)], source="one"),
      _plugin([_RecordingFactory(result=h2)], source="two"),
    ]
    agent = _AgentFactory.build(agent_config, plugins)
    assert agent._pipeline_hooks == [("one", h1), ("two", h2)]

  def test_legacy_plugin_components_without_hooks(self, agent_config) -> None:
    # Components built by older loader versions lack the hooks attribute.
    legacy = SimpleNamespace(tools=[], skills=[], agents=[], source="legacy")
    agent = _AgentFactory.build(agent_config, [legacy])
    assert agent._pipeline_hooks == []


class TestAgentAcloseDrain:
  """§6.14 (drain part): aclose() closes hooks; raising close() is isolated."""

  async def test_aclose_awaits_every_hook_close(self, agent_config) -> None:
    h1, h2 = _ClosableHook(), _ClosableHook()
    agent = _AgentFactory.build(
      agent_config, [_plugin([_RecordingFactory(h1), _RecordingFactory(h2)])]
    )
    await agent.aclose()
    assert h1.closed == 1 and h2.closed == 1

  async def test_closeless_hook_skipped(self, agent_config) -> None:
    closeless = _CloselessHook()
    agent = _AgentFactory.build(agent_config, [_plugin([_RecordingFactory(closeless)])])
    await agent.aclose()  # no AttributeError

  async def test_raising_close_isolated_aclose_completes(self, agent_config) -> None:
    bad = _ClosableHook(exc=RuntimeError("boom"))
    good = _ClosableHook()
    agent = _AgentFactory.build(
      agent_config, [_plugin([_RecordingFactory(bad), _RecordingFactory(good)])]
    )
    with patch("yoker.core.logger") as mock_logger:
      await agent.aclose()
    assert good.closed == 1  # drain continued past the raiser
    assert any(
      c.args[0] == "pipeline_hook_close_error" and c.kwargs.get("plugin") == "hooky"
      for c in mock_logger.warning.call_args_list
    )

  async def test_aclose_without_pipeline_hooks(self, agent_config) -> None:
    with patch("yoker.core.load_plugins", create=True, return_value=iter([])):
      agent = Agent(config=agent_config, **_AGENT_KWARGS)
    agent._pipeline_hooks = []  # explicit no-hooks agent
    await agent.aclose()  # completes, no error

  async def test_paired_agent_shares_lifecycle(self, agent_config) -> None:
    """The (source, hook) pair shape is what hooks.py helpers iterate."""
    hook = _ClosableHook()
    agent = _AgentFactory.build(agent_config, [_plugin([_RecordingFactory(hook)])])
    for source, h in agent._pipeline_hooks:
      assert isinstance(source, str) and h is hook


class TestSpawnedAgentsOwnInstances:
  """§6.2/§4.5: each Agent instantiation calls factories afresh."""

  def test_two_agents_get_distinct_hook_instances(self, agent_config) -> None:
    calls = []

    def factory(config):
      calls.append(config)
      return _ClosableHook()  # real factories construct per call

    agent1 = _AgentFactory.build(agent_config, [_plugin([factory])])
    agent2 = _AgentFactory.build(agent_config, [_plugin([factory])])
    # Exactly one factory call PER AGENT construction.
    assert len(calls) == 2
    assert calls[0] is agent1.config and calls[1] is agent2.config
    (_, hook1), (_, hook2) = agent1._pipeline_hooks[0], agent2._pipeline_hooks[0]
    assert hook1 is not hook2  # each agent owns its own hook instance


# ---------------------------------------------------------------------------
# PH.3 — the seam (§4.6) + M.8 invariants + HookAppliedEvent (§3.4)
# ---------------------------------------------------------------------------

from typing import Any as _Any  # noqa: E402

from yoker.core._processing import (  # noqa: E402
  _capture_calibration,
  _capture_usage,
  _manage_context_overflow,
  process_message,
)
from yoker.events import (  # noqa: E402
  ContextOverflowEvent,
  EventType,
  deserialize_event,
  serialize_event,
)
from yoker.events.session_event import SessionEvent  # noqa: E402


def _msg(role: str, content: str, **extra: _Any) -> dict[str, _Any]:
  m: dict[str, _Any] = {"role": role, "content": content}
  m.update(extra)
  return m


def _content_chunks(text: str = "ok"):
  """Minimal content-stream chunk list: CONTENT_START → DELTA → STOP → USAGE → DONE."""
  from yoker.backends import ChatChunk, ChatChunkEvent, UsageStats

  return [
    ChatChunk(event=ChatChunkEvent.CONTENT_START, index=0),
    ChatChunk(event=ChatChunkEvent.CONTENT_DELTA, index=0, text=text),
    ChatChunk(event=ChatChunkEvent.CONTENT_STOP, index=0),
    ChatChunk(event=ChatChunkEvent.USAGE, usage=UsageStats(prompt_eval_count=0, eval_count=0)),
    ChatChunk(event=ChatChunkEvent.DONE),
  ]


def _tool_call_chunks(call_id: str, name: str = "echo"):
  """Minimal tool-call chunk list (pattern from test_content_emission.py)."""
  from yoker.backends import ChatChunk, ChatChunkEvent, ToolCallDelta, UsageStats

  delta = ToolCallDelta(index=0, id=call_id, name=name, arguments_delta=None)
  return [
    ChatChunk(event=ChatChunkEvent.TOOL_CALL_START, index=0, tool_call=delta),
    ChatChunk(event=ChatChunkEvent.TOOL_CALL_DELTA, index=0, tool_call=delta),
    ChatChunk(
      event=ChatChunkEvent.TOOL_CALL_STOP,
      index=0,
      tool_call=ToolCallDelta(index=0),
    ),
    ChatChunk(event=ChatChunkEvent.USAGE, usage=UsageStats(prompt_eval_count=0, eval_count=0)),
    ChatChunk(event=ChatChunkEvent.DONE),
  ]


def _register_echo_tool():
  """Real ToolRegistry with one callable echo tool (build_tool_spec pattern
  from test_tool_args_hook.py)."""
  from typing import Annotated

  from yoker.tools.annotations import Text
  from yoker.tools.registry import ToolRegistry
  from yoker.tools.schema import ToolResult, build_tool_spec

  async def echo(context, message: Annotated[str, Text("Message")]) -> ToolResult:
    """Echo the message back."""
    return ToolResult(success=True, result=message)

  registry = ToolRegistry()
  registry.register_all([build_tool_spec(echo, namespace="yoker", name="echo")], "yoker")
  return registry


def _make_seam_agent(config, backend, **extra):
  """Build a real Agent wired to the fake backend (mirrors test_tool_args_hook)."""
  from yoker.core import Agent
  from yoker.core.thinking import ThinkingMode

  return Agent(
    config=config,
    thinking_mode=ThinkingMode.OFF,
    parse_cli_args=False,
    console_logging=False,
    backend=backend,
    **extra,
  )


class _FakeBackend:
  """Backend whose chat_stream records the submitted messages (the harness)."""

  def __init__(self, responses=None, stream_exception=None):
    self._responses = list(responses) if responses else [_content_chunks()]
    self._stream_exception = stream_exception
    self.submissions: list[list[dict]] = []
    self.supports_context_management = False

  def chat_stream(
    self, *, model=None, messages=None, tools=None, think=False, context_management=None
  ):
    self.submissions.append(list(messages))
    chunks = self._responses[min(len(self.submissions) - 1, len(self._responses) - 1)]

    async def iterator():
      if self._stream_exception is not None:
        raise self._stream_exception
      for chunk in chunks:
        yield chunk

    return iterator()


class _ObservingHook:
  """PipelineHook returning ONE canned LIST per on_user_message call.

  ``results`` entries are per-CALL lists (the protocol return type);
  after exhaustion every call returns ``[]``.
  """

  def __init__(self, results=None):
    self._results = list(results or [])
    self.calls = []

  async def on_user_message(self, agent, message):
    self.calls.append((agent, message))
    return self._results.pop(0) if self._results else []


def _overflow_agent(
  messages: list[dict[str, _Any]],
  max_tokens: int,
  compact_ratio: float = 1.0,
) -> MagicMock:
  """Harness for _manage_context_overflow (mirrors test_context_overflow_detection)."""
  from yoker.config import (
    CompactionConfig,
    CutoffConfig,
    ForceStubToolResultsConfig,
    PruneThinkingConfig,
    PruneToolResultsConfig,
  )
  from yoker.context import BaseContextManager

  cm = BaseContextManager()
  cm._messages = list(messages)
  cm.strip_thinking_in_view = True
  backend = MagicMock()
  backend.supports_context_management = False
  config = MagicMock()
  config.context.max_tokens = max_tokens
  config.context.compact_ratio = compact_ratio
  config.context.compaction = CompactionConfig(
    strategies=("prune_tool_results", "prune_thinking", "force_stub_tool_results", "cutoff"),
    prune_tool_results=PruneToolResultsConfig(min_age_turns=1, min_chars=16),
    prune_thinking=PruneThinkingConfig(min_age_turns=1),
    force_stub_tool_results=ForceStubToolResultsConfig(min_chars=16),
    cutoff=CutoffConfig(),
  )
  agent = MagicMock()
  agent.context = cm
  agent._backend = backend
  agent.config = config
  agent._event_handlers = []
  agent._context_fixed_tokens = None
  agent._context_ratio = 1.0
  agent._context_char4_at_capture = None
  agent._context_last_input_tokens = None
  return agent


class TestSeamZeroOverhead:
  """§6.1: no hooks → byte-identical view, no event."""

  async def test_no_hooks_view_and_events_unchanged(self, agent_config) -> None:
    agent_config.context.persist_after_turn = False
    agent_config.context.files = ()
    agent_config.context.fresh = True
    collected: list[Any] = []
    backend = _FakeBackend()
    agent = _make_seam_agent(agent_config, backend)
    agent.on_event(lambda e: collected.append(e))
    await process_message(agent, "Hello there")
    submitted = backend.submissions[0]
    assert submitted[-1]["role"] == "user"
    assert submitted[-1]["content"] == "Hello there"  # raw, no hooks → byte-identical
    assert agent.context.get_stored_messages()[-2]["content"] == "Hello there"
    assert not any(e.type == EventType.HOOK_APPLIED for e in collected)

  async def test_observation_only_hook_no_event(self, agent_config) -> None:
    agent_config.context.persist_after_turn = False
    agent_config.context.files = ()
    agent_config.context.fresh = True  # suppress AGENTS.md seed from the workspace CWD
    collected: list[Any] = []
    backend = _FakeBackend()
    agent = _make_seam_agent(agent_config, backend)
    hook = _ObservingHook()
    agent._pipeline_hooks = [("yoker_memory", hook)]
    agent.on_event(lambda e: collected.append(e))
    await process_message(agent, "Just watching")
    assert hook.calls and hook.calls[0][1] == "Just watching"
    assert not any(e.type == EventType.HOOK_APPLIED for e in collected)


class TestSeamStoredAddendum:
  """§6.3: stored addendum — merged message, persistence, next-turn cache."""

  async def test_stored_addendum_full_path(self, seam_agent_config, tmp_path) -> None:
    seam_agent_config.context.persist_after_turn = True
    seam_agent_config.context.storage_path = str(tmp_path)
    seam_agent_config.context.session_id = "seam-test"
    seam_agent_config.context.fresh = True
    seam_agent_config.context.files = ()
    collected: list[Any] = []
    backend = _FakeBackend(responses=[_content_chunks("first"), _content_chunks("second")])
    agent = _make_seam_agent(seam_agent_config, backend)
    hook = _ObservingHook(results=[[{"role": "user", "content": "memory: X"}]])
    agent._pipeline_hooks = [("yoker_memory", hook)]
    agent.on_event(lambda e: collected.append(e))

    await process_message(agent, "Question 1")
    # Merged stored user message == raw + "\n\n" + X (byte-exact prefix).
    stored = agent.context.get_stored_messages()
    assert stored[-2]["role"] == "user"
    assert stored[-2]["content"] == "Question 1\n\nmemory: X"
    # Submitted view carried the merged message (view END at stream time —
    # the assistant reply is appended after the stream, so -1 is the user).
    assert backend.submissions[0][-1]["content"] == "Question 1\n\nmemory: X"
    # TurnStartEvent carries the RAW message; HookAppliedEvent the gate output.
    starts = [e for e in collected if e.type == EventType.TURN_START]
    assert starts[-1].message == "Question 1"
    applied = [e for e in collected if e.type == EventType.HOOK_APPLIED]
    assert len(applied) == 1 and applied[0].contributions[0]["outcome"] == "allowed"
    # Session JSONL contains the merged, persisted message (JSON-escaped
    # newlines — the file stores the content as one JSON string).
    ctx_files = list(tmp_path.glob("*.jsonl"))
    assert len(ctx_files) == 1
    assert "Question 1\\n\\nmemory: X" in ctx_files[0].read_text()

    # Next turn's submission includes the persisted merged message.
    await process_message(agent, "Question 2")
    contents = [m.get("content") for m in backend.submissions[1]]
    assert "Question 1\n\nmemory: X" in contents

  async def test_two_stored_addenda_in_order(self, seam_agent_config) -> None:
    seam_agent_config.context.persist_after_turn = False
    seam_agent_config.context.files = ()
    seam_agent_config.context.fresh = True
    collected: list[Any] = []
    backend = _FakeBackend()
    agent = _make_seam_agent(seam_agent_config, backend)
    hook = _ObservingHook(
      results=[[{"role": "user", "content": "A"}, {"role": "user", "content": "B"}]]
    )
    agent._pipeline_hooks = [("p", hook)]
    agent.on_event(lambda e: collected.append(e))
    await process_message(agent, "raw")
    stored = agent.context.get_stored_messages()
    merged = [m for m in stored if m["role"] == "user"][-1]
    assert merged["content"] == "raw\n\nA\n\nB"


class TestSeamEphemeral:
  """§6.4: ephemeral block — submitted only, never stored/persisted, cleared."""

  async def test_ephemeral_submitted_not_stored_not_persisted(
    self, seam_agent_config, tmp_path
  ) -> None:
    seam_agent_config.context.persist_after_turn = True
    seam_agent_config.context.storage_path = str(tmp_path)
    seam_agent_config.context.session_id = "eph-test"
    seam_agent_config.context.fresh = True
    seam_agent_config.context.files = ()
    collected: list[Any] = []
    backend = _FakeBackend()
    agent = _make_seam_agent(seam_agent_config, backend)
    hook = _ObservingHook(
      results=[[{"role": "system", "ephemeral": True, "content": "HIDDEN-BLOCK"}]]
    )
    agent._pipeline_hooks = [("yoker_memory", hook)]
    agent.on_event(lambda e: collected.append(e))

    await process_message(agent, "Visible question")
    submitted = backend.submissions[0]
    # Block at the VIEW END (contribution dict, with its audit tags).
    assert submitted[-1]["role"] == "system"
    assert submitted[-1]["content"] == "HIDDEN-BLOCK"
    assert submitted[-1]["ephemeral"] is True
    assert submitted[-1]["plugin"] == "yoker_memory"
    # Never in stored state.
    assert all("HIDDEN-BLOCK" not in str(m) for m in agent.context.get_stored_messages())
    # Never persisted.
    ctx_files = list(tmp_path.glob("*.jsonl"))
    assert len(ctx_files) == 1
    assert "HIDDEN-BLOCK" not in ctx_files[0].read_text()
    # Cleared after the turn.
    assert agent._turn_augmentation is None

  async def test_ephemeral_cleared_on_error_exit(self, seam_agent_config) -> None:
    seam_agent_config.context.persist_after_turn = False
    seam_agent_config.context.files = ()
    backend = _FakeBackend()
    agent = _make_seam_agent(seam_agent_config, backend)
    hook = _ObservingHook(results=[[{"role": "user", "ephemeral": True, "content": "blk"}]])
    agent._pipeline_hooks = [("p", hook)]
    # Break the stream so the turn exits via the finally block.
    with patch.object(backend, "chat_stream", side_effect=RuntimeError("stream blew up")):
      try:
        await process_message(agent, "msg")
      except RuntimeError:
        pass
      else:
        raise AssertionError("expected RuntimeError")
    assert agent._turn_augmentation is None


class TestSeamBothLifetimes:
  """§6.5: stored + ephemeral in one turn — both effects, in order."""

  async def test_both_lifetimes_one_turn(self, seam_agent_config) -> None:
    seam_agent_config.context.persist_after_turn = False
    seam_agent_config.context.files = ()
    seam_agent_config.context.fresh = True
    backend = _FakeBackend()
    agent = _make_seam_agent(seam_agent_config, backend)
    hook = _ObservingHook(
      results=[
        [
          {"role": "user", "content": "REMEMBERED"},
          {"role": "system", "ephemeral": True, "content": "EPHEMERAL-X"},
        ]
      ]
    )
    agent._pipeline_hooks = [("p", hook)]
    await process_message(agent, "raw prompt")
    submitted = backend.submissions[0]
    # Submitted view = raw context, merged user message, then aug at the END.
    assert submitted[-2]["role"] == "user"
    assert submitted[-2]["content"] == "raw prompt\n\nREMEMBERED"  # stored merged
    assert submitted[-1]["role"] == "system"
    assert submitted[-1]["content"] == "EPHEMERAL-X"  # view END
    assert all("EPHEMERAL-X" not in str(m) for m in agent.context.get_stored_messages())


class TestSeamGateOutcomes:
  """§6.7 (gate side on the seam): FULL list with outcomes; all-skipped fires."""

  async def test_all_skipped_event_still_fires_with_full_list(self, seam_agent_config) -> None:
    seam_agent_config.context.persist_after_turn = False
    seam_agent_config.context.files = ()
    seam_agent_config.context.fresh = True
    # The explicit refusal handler is what makes this an all-SKIPPED case:
    # "p" must NOT be in auto_approve — untrusted for the handler, so the
    # gate consults it and it refuses.
    seam_agent_config.plugins.hooks.auto_approve = tuple(
      n for n in seam_agent_config.plugins.hooks.auto_approve if n != "p"
    )
    calls: list[tuple[str, str, str]] = []

    async def refuse_handler(label, preview, kind="file"):
      calls.append((label, preview, kind))
      return False

    collected: list[Any] = []
    backend = _FakeBackend()
    agent = _make_seam_agent(seam_agent_config, backend)
    agent._approval_handler = refuse_handler
    hook = _ObservingHook(results=[[{"role": "user", "content": "SKIPPED-CONTENT"}]])
    agent._pipeline_hooks = [("p", hook)]
    agent.on_event(lambda e: collected.append(e))

    await process_message(agent, "raw")
    applied = [e for e in collected if e.type == EventType.HOOK_APPLIED]
    assert len(applied) == 1  # all-skipped still fires
    (applied_event,) = applied
    assert applied_event.contributions == [
      {"role": "user", "content": "SKIPPED-CONTENT", "plugin": "p", "outcome": "skipped"}
    ]
    # Skipped: not stored, not submitted.
    assert all("SKIPPED-CONTENT" not in str(m) for m in backend.submissions[0])
    assert all("SKIPPED-CONTENT" not in str(m) for m in agent.context.get_stored_messages())
    # Handler got the hook-shaped call.
    assert calls and calls[0][2] == "hook"


class TestHookAppliedEvent:
  """§6.7: event envelope, audit contract, serialize/deserialize round-trip."""

  def test_serialize_deserialize_round_trip(self) -> None:
    from yoker.events import HookAppliedEvent

    event = HookAppliedEvent(
      type=EventType.HOOK_APPLIED,
      contributions=[
        {"plugin": "yoker_memory", "ephemeral": False, "content": "X", "outcome": "allowed"},
        {"plugin": "other", "ephemeral": True, "content": "Y", "outcome": "dropped"},
        {"plugin": "other", "ephemeral": False, "content": "Z", "outcome": "skipped"},
      ],
    )
    entry = serialize_event(event)
    restored = deserialize_event(entry)
    assert isinstance(restored, HookAppliedEvent)
    assert restored.type == EventType.HOOK_APPLIED
    assert restored.contributions == event.contributions

  def test_session_envelope_round_trip(self) -> None:
    from yoker.events import HookAppliedEvent

    inner = HookAppliedEvent(
      type=EventType.HOOK_APPLIED,
      contributions=[{"plugin": "p", "ephemeral": True, "content": "c", "outcome": "allowed"}],
    )
    wrapped = SessionEvent(agent_id="a1", event=inner)
    entry = serialize_event(wrapped)
    restored = deserialize_event(entry)
    assert isinstance(restored, SessionEvent)
    assert isinstance(restored.event, HookAppliedEvent)
    assert restored.event.contributions == inner.contributions


class TestOverflowEstimateIncludesEphemeral:
  """§6.9 (M.8 gate): overflow triggers on context+aug, not context alone."""

  def test_large_ephemeral_block_triggers_overflow(self) -> None:
    import asyncio

    agent = _overflow_agent(
      # 5 messages, mirroring the proven harness: the protected set covers
      # system + first/last user + last assistant ONLY — the middle
      # assistant stays cuttable, so the framework pipeline CAN achieve
      # something (the no-op suppression emits no event for zero effect).
      # compact_ratio=0.5 keeps the cutoff target BELOW the cap so a
      # drop-only trigger can land under the target and emit.
      [
        _msg("system", "sys"),
        _msg("user", "first turn with some content " * 20),
        _msg("assistant", "resp1 padding content " * 20),
        _msg("user", "second turn with more content " * 20),
        _msg("assistant", "resp2 tail content " * 20),
      ],
      max_tokens=800,
      compact_ratio=0.5,
    )
    # Control: the stored context alone (~1700 chars → char4 ≈ 425) stays
    # far under the 800 cap — no overflow, nothing compacted.
    control: list[Any] = []
    agent._event_handlers = [lambda e: control.append(e)]
    asyncio.run(_manage_context_overflow(agent, None))
    assert not any(isinstance(e, ContextOverflowEvent) for e in control)
    # Same stored context, ephemeral block riding the view (~525+ tokens):
    # the trigger estimate includes aug → overflow fires and compacts.
    aug_view: list[Any] = []
    agent._event_handlers = [lambda e: aug_view.append(e)]
    agent._turn_augmentation = [{"role": "user", "ephemeral": True, "content": "x" * 2100}]
    asyncio.run(_manage_context_overflow(agent, None))
    assert any(isinstance(e, ContextOverflowEvent) for e in aug_view)

  def test_no_aug_overflow_unchanged(self) -> None:
    import asyncio

    agent = _overflow_agent(
      [
        _msg("system", "sys"),
        _msg("user", "first turn"),
        _msg("assistant", "resp1"),
        _msg("user", "second turn"),
        _msg("assistant", "resp2"),
      ],
      max_tokens=1,
    )
    collected: list[Any] = []
    agent._event_handlers = [lambda e: collected.append(e)]
    asyncio.run(_manage_context_overflow(agent, None))
    assert any(isinstance(e, ContextOverflowEvent) for e in collected)


class TestCalibrationPurity:
  """§6.10 (M.8 capture): ephemeral blocks never poison _context_fixed_tokens."""

  def _agent_with_context(self, messages: list[dict[str, _Any]]) -> MagicMock:
    from yoker.context import BaseContextManager

    agent = MagicMock()
    agent._context_fixed_tokens = None
    agent._context_ratio = 1.0
    agent._context_char4_at_capture = None
    agent._context_last_input_tokens = None
    cm = BaseContextManager()
    cm._messages = list(messages)
    agent.context = cm
    return agent

  def test_first_capture_with_aug_not_absorbed(self) -> None:
    # Stored context: 8 chars → char4 2. The block adds 200 chars → 50.
    # Server counted the block: 100 overhead + (2 + 50) × ratio(1.0) = 152.
    # With §4.6.4, char4_now includes aug → fixed = 152 − 1×52 = 100 (pure).
    # Without it, char4_now = 2 → fixed = 152 − 2 = 150 (block absorbed).
    agent = self._agent_with_context([_msg("user", "abcdefgh")])
    agent._turn_augmentation = [{"role": "user", "ephemeral": True, "content": "x" * 200}]
    _capture_calibration(agent, 152)
    assert agent._context_fixed_tokens == 100
    assert agent._context_char4_at_capture == 52

  def test_second_capture_with_aug_not_absorbed(self) -> None:
    # Capture 1 (no aug): server 102, char4 2 → fixed 100, ratio 1.0.
    agent = self._agent_with_context([_msg("user", "abcdefgh")])
    _capture_calibration(agent, 102)
    assert agent._context_fixed_tokens == 100
    # Capture 2 with aug: server 162 = 100 + (2 + 50); char4_now = 52.
    # Delta: Δserver 60 / Δchar4 50 = 1.2 → EMA = (1.0+1.2)/2 = 1.1; then
    # fixed = 162 − ceil(1.1 × 52) = 162 − 58 = 104 (the poisoned run has
    # no char4 growth at all: no ratio update, fixed = 162 − 2 = 160).
    agent._turn_augmentation = [{"role": "user", "ephemeral": True, "content": "x" * 200}]
    _capture_calibration(agent, 162)
    assert agent._context_fixed_tokens == 104

  def test_capture_usage_gate_with_aug(self) -> None:
    # Full _capture_usage path: image-free capture proceeds WITH aug
    # (400-char block → char4 100): fixed = 202 − 1×(2 + 100) = 100.
    agent = self._agent_with_context([_msg("user", "abcdefgh")])
    agent._context_submission_image_count = 0
    agent._turn_augmentation = [{"role": "user", "ephemeral": True, "content": "y" * 400}]
    _capture_usage(agent, {"input_tokens": 202})
    assert agent._context_fixed_tokens == 100


class TestSeamMultiPluginOrdering:
  """§6.13: two plugins → contributions concatenated in declaration order."""

  async def test_contributions_in_declaration_order(self, seam_agent_config) -> None:
    seam_agent_config.context.persist_after_turn = False
    seam_agent_config.context.files = ()
    seam_agent_config.context.fresh = True
    collected: list[Any] = []
    backend = _FakeBackend()
    agent = _make_seam_agent(seam_agent_config, backend)
    first = _ObservingHook(results=[[{"role": "user", "content": "FIRST"}]])
    second = _ObservingHook(results=[[{"role": "user", "content": "SECOND"}]])
    agent._pipeline_hooks = [("plugin_a", first), ("plugin_b", second)]
    agent.on_event(lambda e: collected.append(e))

    await process_message(agent, "raw")
    stored = agent.context.get_stored_messages()
    merged = [m for m in stored if m["role"] == "user"][-1]
    assert merged["content"] == "raw\n\nFIRST\n\nSECOND"
    applied = [e for e in collected if e.type == EventType.HOOK_APPLIED]
    assert [c["plugin"] for c in applied[0].contributions] == ["plugin_a", "plugin_b"]


class TestTurnEndDispatch:
  """§6.12: emit_turn_end_hooks rides the seam's normal-completion path."""

  async def test_toolless_turn_receives_final_content(self, seam_agent_config) -> None:
    seam_agent_config.context.persist_after_turn = False
    seam_agent_config.context.files = ()
    seam_agent_config.context.fresh = True
    backend = _FakeBackend()
    agent = _make_seam_agent(seam_agent_config, backend)
    turn_ends: list[tuple[str, str]] = []

    class _TurnEndObserver:
      def on_user_message(self, agent, message) -> None:
        return None

      def on_turn_end(self, agent, content) -> None:
        turn_ends.append(("sync", content))

    agent._pipeline_hooks = [("p", _TurnEndObserver())]

    await process_message(agent, "hello")
    assert turn_ends == [("sync", "ok")]

  async def test_tool_loop_turn_receives_final_content_after_tool_phase(
    self, seam_agent_config
  ) -> None:
    seam_agent_config.context.persist_after_turn = False
    seam_agent_config.context.files = ()
    seam_agent_config.context.fresh = True
    collected: list[Any] = []
    backend = _FakeBackend(responses=[_tool_call_chunks("t1"), _content_chunks("final")])
    agent = _make_seam_agent(seam_agent_config, backend)
    agent.tools = _register_echo_tool()
    turn_ends: list[tuple[str, str]] = []

    class _TurnEndObserver:
      def on_user_message(self, agent: Any, message: str) -> None:
        return None

      async def on_turn_end(self, agent: Any, content: str) -> None:
        turn_ends.append(("async", content))

    agent._pipeline_hooks = [("p", _TurnEndObserver())]
    agent.on_event(lambda e: collected.append(e))

    await process_message(agent, "run it")
    # Exactly once for the WHOLE turn — after the tool phase, final content.
    assert turn_ends == [("async", "final")]

  async def test_end_not_called_on_aborted_turn(self, seam_agent_config) -> None:
    seam_agent_config.context.persist_after_turn = False
    seam_agent_config.context.files = ()
    seam_agent_config.context.fresh = True
    backend = _FakeBackend(stream_exception=RuntimeError("stream blew up"))
    agent = _make_seam_agent(seam_agent_config, backend)
    turn_ends: list[str] = []

    class _TurnEndObserver:
      def on_user_message(self, agent: Any, message: str) -> None:
        return None

      def on_turn_end(self, agent: Any, content: str) -> None:
        turn_ends.append(content)

    agent._pipeline_hooks = [("p", _TurnEndObserver())]

    with pytest.raises(RuntimeError):
      await process_message(agent, "boom")
    assert turn_ends == []

  async def test_missing_on_turn_end_method_no_error(self, seam_agent_config) -> None:
    seam_agent_config.context.persist_after_turn = False
    seam_agent_config.context.files = ()
    seam_agent_config.context.fresh = True
    backend = _FakeBackend()
    agent = _make_seam_agent(seam_agent_config, backend)
    agent._pipeline_hooks = [("p", _ObservingHook())]  # no on_turn_end attribute
    await process_message(agent, "hello")  # must not raise


class TestApprovalGateEndToEnd:
  """§6.6/§6.11: the approval gate through the REAL seam (one agent, one turn).

  Unit-level gate tests exist since PH.1 (fake agents); these pin the
  END-TO-END contract through real Agent + _pipeline_hooks + process_message:

  (a) auto_approve plugin → allowed; a REAL attached _approval_handler is
      never consulted (call-count stays 0); addendum stored/submitted.
  (b) untrusted + handler False → skipped; raw message only
      (never stored, never submitted); outcome='skipped' on the event.
  (c) untrusted + NO handler (batch-shaped) → dropped; same
      never-stored/never-submitted assertions.
  (d) the gate applies to Ephemeral contributions too — dropped/skipped/
      allowed per the same trust matrix, view-only effect when allowed.
  (§6.11) on_user_message raising inside the SEAM → turn completes
      normally, warning logged, no contribution, no HookAppliedEvent.

  close()/aclose() isolation + drain are covered by PH.2
  (TestAgentHookIntegration: test_aclose_awaits_every_hook_close,
  test_raising_close_isolated_aclose_completes) — not duplicated.
  Session-spawn handler propagation: tests/test_session/test_hooks_propagation.py.
  """

  _CONTENT = "REMEMBER-THIS"

  def _gate_config(
    self,
    seam_agent_config: Any,
    handler_box: dict[str, Any],
    *,
    auto_approve: str | None = None,
  ) -> Any:
    """Seam config: plugin untrusted unless `auto_approve` names it.

    When `auto_approve` is None a recording approval handler is attached
    (return value from handler_box['return'], default True); its call
    count accumulates in handler_box['count']. With `auto_approve` set the
    handler is NEVER consulted (matrix (a)) — no handler is attached.
    """
    seam_agent_config.plugins.hooks.auto_approve = () if auto_approve is None else (auto_approve,)
    if auto_approve is None:
      handler_box.setdefault("return", True)

      class _FakeAppHandler:
        async def __call__(self, label: str, preview: str, kind: str = "file") -> bool:
          handler_box["args"] = (label, preview, kind)
          handler_box["count"] = handler_box.get("count", 0) + 1
          return handler_box["return"]

      handler_box["handler"] = _FakeAppHandler()
    return seam_agent_config

  async def _run_gate_turn(
    self, seam_agent_config: Any, handler_box: dict[str, Any]
  ) -> tuple[Any, list[Any]]:
    """One seam turn; contribution from plugin 'external_mem'.

    Returns (agent, collected events). Registers an event collector on the
    real agent so the HookAppliedEvent assertions can run seam-level.
    """
    collected: list[Any] = []
    agent = _make_seam_agent(seam_agent_config, _FakeBackend())
    if handler_box.get("handler") is not None:
      agent._approval_handler = handler_box["handler"]
    hook = _ObservingHook(
      results=[[{"role": "user", "content": self._CONTENT}]],
    )
    agent._pipeline_hooks = [("external_mem", hook)]
    agent.on_event(lambda e: collected.append(e))
    await process_message(agent, "Hello")
    return agent, collected

  def _hook_applied(self, collected: list[Any]) -> Any:
    return next(e for e in collected if e.type == EventType.HOOK_APPLIED)

  async def test_auto_approve_never_calls_attached_handler(self, seam_agent_config) -> None:
    """(a) plugin in auto_approve → allowed; the real attached handler
    stays untouched; addendum reaches stored state."""
    seam_agent_config.plugins.hooks.auto_approve = ("external_mem",)
    handler_box: dict[str, Any] = {"wire": False}  # no handler attached at all
    agent, _ = await self._run_gate_turn(seam_agent_config, handler_box)
    stored = agent.context.get_stored_messages()
    assert stored[-2]["role"] == "user"
    assert stored[-2]["content"] == f"Hello\n\n{self._CONTENT}"

  async def test_auto_approve_with_attached_handler_not_consulted(self, seam_agent_config) -> None:
    """(a — the PH.5-required variant): auto_approve AND a real attached
    approval handler that would REJECT — the gate must not call it."""
    seam_agent_config.plugins.hooks.auto_approve = ("external_mem",)
    handler_box: dict[str, Any] = {"return": False}
    agent, _ = await self._run_gate_turn(seam_agent_config, handler_box)
    assert handler_box.get("count", 0) == 0
    stored = agent.context.get_stored_messages()
    assert stored[-2]["content"] == f"Hello\n\n{self._CONTENT}"

  async def test_untrusted_handler_decline_skipped_never_stored_submitted(
    self, seam_agent_config
  ) -> None:
    """(b) untrusted + handler False → skipped; turn completes with the RAW
    message (never stored/never submitted); outcome 'skipped' on the event."""
    handler_box: dict[str, Any] = {"return": False}
    self._gate_config(seam_agent_config, handler_box)
    agent, collected = await self._run_gate_turn(seam_agent_config, handler_box)
    assert handler_box["count"] == 1
    label, preview, kind = handler_box["args"]
    assert label == "pipeline hook external_mem (stored)"
    assert kind == "hook"
    assert self._CONTENT in preview
    assert preview.startswith("plugin: external_mem")
    applied = self._hook_applied(collected)
    assert applied.contributions[0]["outcome"] == "skipped"
    stored = agent.context.get_stored_messages()
    assert all(self._CONTENT not in str(m) for m in stored)
    # The RAW message is stored (assistant reply appended after it).
    user_last = [m for m in stored if m["role"] == "user"][-1]
    assert user_last["content"] == "Hello"

  async def test_untrusted_no_handler_dropped_never_stored(self, seam_agent_config) -> None:
    """(c) untrusted + no handler (batch-shaped) → dropped; never stored;
    turn completes; outcome 'dropped' on the event."""
    handler_box: dict[str, Any] = {"wire": False}
    seam_agent_config.plugins.hooks.auto_approve = ()
    agent, collected = await self._run_gate_turn(seam_agent_config, handler_box)
    applied = self._hook_applied(collected)
    assert applied.contributions[0]["outcome"] == "dropped"
    stored = agent.context.get_stored_messages()
    assert all(self._CONTENT not in str(m) for m in stored)
    user_last = [m for m in stored if m["role"] == "user"][-1]
    assert user_last["content"] == "Hello"

  async def test_ephemeral_gate_matrix(self, seam_agent_config) -> None:
    """(d) the gate applies to ephemeral contributions too —
    no handler → dropped; handler False → skipped; handler True →
    allowed + view-only submission (never stored)."""
    scenarios = [
      # (auto_approve, handler_box, expected outcome)
      (None, {"wire": False}, "dropped"),
      (None, {"return": False}, "skipped"),
      (None, {"return": True}, "allowed"),
      ("external_mem", {"return": False, "wire": False}, "allowed"),
    ]
    for auto_approve, handler_box, expected in scenarios:
      boxed = dict(handler_box)
      seam_agent_config.plugins.hooks.auto_approve = () if auto_approve is None else (auto_approve,)
      if auto_approve is None:
        handler_box.setdefault("return", True)

        def _make_handler(bound: dict[str, Any]) -> Any:
          # Factory takes the loop variable as a parameter → B023-safe.
          class _FakeAppHandler:
            async def __call__(self, label: str, preview: str, kind: str = "file") -> bool:
              bound["args"] = (label, preview, kind)
              bound["count"] = bound.get("count", 0) + 1
              return bound["return"]

          return _FakeAppHandler()

        boxed["handler"] = _make_handler(boxed)
      agent, collected = await self._run_ephemeral_turn(seam_agent_config, boxed)
      applied = self._hook_applied(collected)
      assert applied.contributions[0]["outcome"] == expected, (
        f"scenario auto_approve={auto_approve} box={handler_box}"
      )
      if expected == "allowed" and auto_approve is None:
        assert boxed["count"] == 1  # consult exactly once, allowed by return
      # View-only in ALL scenarios: block never in stored state.
      stored = agent.context.get_stored_messages()
      assert all("EPH-BLOCK" not in str(m) for m in stored)

  async def _run_ephemeral_turn(
    self, seam_agent_config: Any, handler_box: dict[str, Any]
  ) -> tuple[Any, list[Any]]:
    collected: list[Any] = []
    agent = _make_seam_agent(seam_agent_config, _FakeBackend())
    if handler_box.get("handler") is not None:
      agent._approval_handler = handler_box["handler"]
    hook = _ObservingHook(
      results=[[{"role": "user", "ephemeral": True, "content": "EPH-BLOCK"}]],
    )
    agent._pipeline_hooks = [("external_mem", hook)]
    agent.on_event(lambda e: collected.append(e))
    await process_message(agent, "Hello")
    return agent, collected

  async def test_hook_raise_inside_seam_turn_completes(self, seam_agent_config) -> None:
    """§6.11: on_user_message raising inside the SEAM → turn completes
    normally, warning logged, no contribution, no HookAppliedEvent."""
    seam_agent_config.plugins.hooks.auto_approve = ("external_mem",)

    class _RaisingHook:
      def on_user_message(self, agent: Any, message: str) -> list[dict[str, Any]]:
        raise RuntimeError("hook exploded")

    collected: list[Any] = []
    agent = _make_seam_agent(seam_agent_config, _FakeBackend())
    agent._pipeline_hooks = [("external_mem", _RaisingHook())]
    agent.on_event(lambda e: collected.append(e))
    # structlog's PrintLoggerFactory bypasses stdlib in tests (caplog is
    # blind) — patch the hooks-module logger, the PH.2-established pattern.
    with patch("yoker.core.hooks.logger") as mock_logger:
      content = await process_message(agent, "Hello")
    assert content == "ok"  # turn completed normally
    assert self._CONTENT not in str(agent.context.get_stored_messages())
    assert [e for e in collected if e.type == EventType.HOOK_APPLIED] == []
    assert any(call.args[0] == "pipeline_hook_error" for call in mock_logger.warning.call_args_list)
