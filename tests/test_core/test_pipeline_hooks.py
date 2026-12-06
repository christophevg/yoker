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
