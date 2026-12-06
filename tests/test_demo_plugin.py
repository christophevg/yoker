"""Tests for the demo plugin.

Validates that the demo plugin can be discovered, loaded, and its components
registered correctly with the function-as-tool API.
"""

import pytest

from yoker.config import Config
from yoker.tools.schema import build_tool_spec


class TestDemoPluginDiscovery:
  """Test plugin discovery."""

  def test_demo_plugin_can_be_imported(self) -> None:
    """Demo plugin package should be importable."""
    import yoker_plugin_demo

    assert hasattr(yoker_plugin_demo, "__YOKER_MANIFEST__")

  def test_demo_plugin_yoker_submodule_can_be_imported(self) -> None:
    """Demo plugin yoker submodule should be importable."""
    import yoker_plugin_demo

    assert hasattr(yoker_plugin_demo, "__YOKER_MANIFEST__")
    assert hasattr(yoker_plugin_demo, "echo")


class TestDemoPluginManifest:
  """Test plugin manifest declaration."""

  def test_manifest_has_echo_tool(self) -> None:
    """Manifest should declare the echo tool callable."""
    from yoker_plugin_demo import __YOKER_MANIFEST__

    assert len(__YOKER_MANIFEST__.tools) == 1
    tool = __YOKER_MANIFEST__.tools[0]
    spec = build_tool_spec(tool)
    assert spec.name == "echo"

  def test_manifest_declares_skills_dir(self) -> None:
    """Manifest should declare skills directory."""
    from yoker_plugin_demo import __YOKER_MANIFEST__

    assert __YOKER_MANIFEST__.skills_dir == "skills"

  def test_manifest_declares_agents_dir(self) -> None:
    """Manifest should declare agents directory."""
    from yoker_plugin_demo import __YOKER_MANIFEST__

    assert __YOKER_MANIFEST__.agents_dir == "agents"

  def test_manifest_declares_config_class(self) -> None:
    """Manifest should declare the plugin's typed tool config class (TODO 7.2)."""
    from yoker_plugin_demo import __YOKER_MANIFEST__, DemoPluginConfig

    from yoker.config import ToolConfig

    assert __YOKER_MANIFEST__.config_class is DemoPluginConfig
    assert issubclass(DemoPluginConfig, ToolConfig)
    # Per-tool configs are nested on the plugin root class (owner shape).
    assert hasattr(DemoPluginConfig(), "echo")

  def test_echo_config_default_preserves_behavior(self) -> None:
    """Default prefix must preserve the pre-config output exactly."""
    from yoker_plugin_demo import DemoPluginConfig

    assert DemoPluginConfig().echo.prefix == "Echo: "


class TestEchoTool:
  """Test echo tool implementation."""

  @pytest.fixture
  def echo_spec(self):
    """Build a ToolSpec for the echo function."""
    from yoker_plugin_demo import echo

    return build_tool_spec(echo)

  @pytest.fixture
  def echo_ctx(self):
    """Build a minimal ToolContext with the default plugin-root config.

    Direct calls must inject ctx themselves; in production the executor
    builds it via _build_tool_context (TODO 7.2). Plugin tools receive the
    plugin's TOP-LEVEL config and navigate their own hierarchy.
    """
    from yoker_plugin_demo import DemoPluginConfig

    from yoker.config import ToolsSharedConfig
    from yoker.tools.context import ToolContext

    return ToolContext(config=DemoPluginConfig(), shared=ToolsSharedConfig(), backends={})

  @pytest.mark.asyncio
  async def test_echo_tool_returns_input_with_prefix(self, echo_spec, echo_ctx) -> None:
    """Echo tool should return input message with 'Echo: ' prefix."""
    result = echo_spec.execute(message="Hello, World!", ctx=echo_ctx)

    assert result == "Echo: Hello, World!"

  @pytest.mark.asyncio
  async def test_echo_tool_handles_empty_string(self, echo_spec, echo_ctx) -> None:
    """Echo tool should handle empty string input."""
    result = echo_spec.execute(message="", ctx=echo_ctx)

    assert result == "Echo: "

  @pytest.mark.asyncio
  async def test_echo_tool_coerces_non_string(self, echo_spec, echo_ctx) -> None:
    """Echo tool stringifies non-string input."""
    result = echo_spec.execute(message=123, ctx=echo_ctx)

    assert result == "Echo: 123"

  @pytest.mark.asyncio
  async def test_echo_tool_uses_configured_prefix(self) -> None:
    """Echo tool navigates the plugin-root config to its own tool config."""
    from yoker_plugin_demo import DemoPluginConfig, EchoToolConfig, echo

    from yoker.config import ToolsSharedConfig
    from yoker.tools.context import ToolContext

    spec = build_tool_spec(echo)
    ctx = ToolContext(
      config=DemoPluginConfig(echo=EchoToolConfig(prefix="Custom: ")),
      shared=ToolsSharedConfig(),
      backends={},
    )

    result = spec.execute(message="Hello", ctx=ctx)

    assert result == "Custom: Hello"

  def test_echo_tool_has_correct_name(self, echo_spec) -> None:
    """Echo tool should have 'echo' as its name."""
    assert echo_spec.name == "echo"

  def test_echo_tool_has_description(self, echo_spec) -> None:
    """Echo tool should have a description."""
    assert echo_spec.description != ""

  def test_echo_tool_has_valid_schema(self, echo_spec) -> None:
    """Echo tool should have a valid OpenAI function schema."""
    schema = echo_spec.schema

    assert schema["type"] == "function"
    assert schema["function"]["name"] == "echo"
    assert "message" in schema["function"]["parameters"]["properties"]
    assert "message" in schema["function"]["parameters"]["required"]


class TestDemoPluginLoading:
  """Test plugin loading through the plugin system."""

  def test_load_demo_plugin(self) -> None:
    """Demo plugin should be loadable via load_plugin()."""
    from yoker.plugins import load_plugin

    plugin = load_plugin("yoker_plugin_demo")

    assert plugin is not None
    assert plugin.source == "yoker_plugin_demo"
    assert len(plugin.tools) == 1
    # PH.6: hook factories from the manifest survive the load.
    assert len(plugin.hooks) == 2
    # Tools are now ToolSpec objects (not raw callables)
    assert plugin.tools[0].simple_name == "echo"
    assert plugin.tools[0].namespace == "yoker_plugin_demo"
    assert plugin.tools[0].name == "yoker_plugin_demo:echo"

  def test_load_demo_plugin_skills(self) -> None:
    """Demo plugin should provide skills from skills directory."""
    from yoker.plugins import load_skills_from_package

    skills = load_skills_from_package("yoker_plugin_demo", skills_dir="skills")

    # Should load at least the greeting skill
    assert len(skills) >= 1
    greeting_skill = next((s for s in skills if s.simple_name == "greeting"), None)
    assert greeting_skill is not None
    assert greeting_skill.namespace == "yoker_plugin_demo"
    assert greeting_skill.name == "yoker_plugin_demo:greeting"

  def test_load_demo_plugin_agents(self) -> None:
    """Demo plugin should provide agents from agents directory."""
    from yoker.plugins import load_agents_from_package

    agents = load_agents_from_package("yoker_plugin_demo", agents_dir="agents")

    # Should load at least the demo agent
    assert len(agents) >= 1
    demo_agent = next((a for a in agents if "demo" in a.name), None)
    assert demo_agent is not None
    # Agent name should be namespaced
    assert ":" in demo_agent.name


class TestDemoPluginRegistration:
  """Test plugin registration with registries."""

  def test_register_demo_tool_with_namespace(self) -> None:
    """Demo tool should be registerable with namespace prefix."""
    from yoker.plugins import load_plugin
    from yoker.tools import ToolRegistry

    plugin = load_plugin("yoker_plugin_demo")
    assert plugin is not None

    registry = ToolRegistry()
    # register_tools/register_skills free functions were removed (Batch 2);
    # registration now lives on the registries via register_all.
    registry.register_all(plugin.tools, namespace="yoker_plugin_demo")

    assert len(registry) == 1
    assert "yoker_plugin_demo:echo" in registry
    assert registry.get("yoker_plugin_demo:echo") is not None

  def test_register_demo_skill_with_namespace(self) -> None:
    """Demo skill should be registerable with namespace prefix."""
    from yoker.plugins import load_skills_from_package
    from yoker.skills import SkillRegistry

    skills = load_skills_from_package("yoker_plugin_demo", skills_dir="skills")

    registry = SkillRegistry()
    # register_skills free function was removed (Batch 2); use the registry's
    # register_all method instead.
    registry.register_all(skills, namespace="yoker_plugin_demo")

    assert len(registry) >= 1
    assert "yoker_plugin_demo:greeting" in registry
    assert registry.get("yoker_plugin_demo:greeting") is not None


class TestDemoPluginPipelineHooks:
  """PH.6: the demo plugin's hook factories + opt-in config flags.

  Pure factory-level tests (the demo consumes the public seam contract;
  the gate itself is E2E-tested in test_core/test_pipeline_hooks.py).
  Factories receive the agent's full ``Config``; the typed plugin config
  lives at ``config.tools.yoker_plugin_demo`` when the bootstrap augments
  the schema, and is ABSENT on a plain ``Config()`` (fail-safe defaults).
  """

  def _config_with_flags(self, **flags: bool) -> Config:
    """Config whose tools.yoker_plugin_demo carries the given flags.

    Mirrors production schema augmentation: the bootstrap installs the
    plugin's typed config class as ``config.tools.<pkg>`` and TOML
    populates it — here we assign the instance directly.
    """
    from yoker_plugin_demo import DemoPluginConfig

    config = Config()
    config.tools.yoker_plugin_demo = DemoPluginConfig(**flags)
    return config

  def test_config_fields_default_false(self) -> None:
    """Both hook flags default to False — hooks are strictly opt-in."""
    from yoker_plugin_demo import DemoPluginConfig

    demo = DemoPluginConfig()
    assert demo.demo_addendum is False
    assert demo.demo_ephemeral is False

  def test_manifest_declares_hook_factories(self) -> None:
    """The manifest registers the two factories (no hook instances)."""
    from yoker_plugin_demo import __YOKER_MANIFEST__, make_addendum_hook, make_turn_counter_hook

    assert __YOKER_MANIFEST__.hooks == [make_turn_counter_hook, make_addendum_hook]

  def test_turn_counter_factory_always_returns_hook(self) -> None:
    """The observation hook is harmless — installed unconditionally."""
    from yoker_plugin_demo import TurnCounterHook, make_turn_counter_hook

    hook = make_turn_counter_hook(Config())
    assert isinstance(hook, TurnCounterHook)

  def test_factory_opt_out_when_flags_false(self) -> None:
    """flags False → make_addendum_hook returns None (no hook installed)."""
    from yoker_plugin_demo import make_addendum_hook

    assert make_addendum_hook(self._config_with_flags()) is None
    assert (
      make_addendum_hook(self._config_with_flags(demo_addendum=False, demo_ephemeral=False)) is None
    )

  def test_factory_opts_in_on_demo_addendum(self) -> None:
    """demo_addendum=True → hook produced; returns a STORED contribution
    tagged with the demo marker."""
    from yoker_plugin_demo import AddendumDemoHook, make_addendum_hook

    hook = make_addendum_hook(self._config_with_flags(demo_addendum=True))
    assert isinstance(hook, AddendumDemoHook)
    items = hook.on_user_message(None, "User prompt")
    assert items is not None and len(items) == 1
    assert items[0]["role"] == "user"
    assert "ephemeral" not in items[0]
    assert items[0]["content"].startswith("<demo-addendum>")
    assert items[0]["content"].endswith("</demo-addendum>")

  def test_factory_opts_in_on_demo_ephemeral(self) -> None:
    """demo_ephemeral=True → EPHEMERAL contribution with its own marker."""
    from yoker_plugin_demo import AddendumDemoHook, make_addendum_hook

    hook = make_addendum_hook(self._config_with_flags(demo_ephemeral=True))
    assert isinstance(hook, AddendumDemoHook)
    items = hook.on_user_message(None, "User prompt")
    assert items is not None and len(items) == 1
    assert items[0]["ephemeral"] is True
    assert items[0]["role"] == "user"
    assert items[0]["content"].startswith("<demo-ephemeral>")
    assert items[0]["content"].endswith("</demo-ephemeral>")

  def test_both_flags_yield_two_contributions_in_order(self) -> None:
    """Both flags → stored addendum first, then the ephemeral block."""
    from yoker_plugin_demo import make_addendum_hook

    hook = make_addendum_hook(self._config_with_flags(demo_addendum=True, demo_ephemeral=True))
    items = hook.on_user_message(None, "User prompt")
    assert items is not None and len(items) == 2
    assert items[0]["content"].startswith("<demo-addendum>")
    assert "ephemeral" not in items[0]
    assert items[1]["content"].startswith("<demo-ephemeral>")
    assert items[1]["ephemeral"] is True

  def test_hook_is_stateless_across_calls(self) -> None:
    """Run every turn — no accumulation: two calls give identical items."""
    from yoker_plugin_demo import make_addendum_hook

    hook = make_addendum_hook(self._config_with_flags(demo_addendum=True, demo_ephemeral=True))
    first = hook.on_user_message(None, "Turn one")
    second = hook.on_user_message(None, "Turn two")
    assert first == second

  def test_turn_counter_contributes_nothing(self) -> None:
    """No-contribution path: on_user_message returns None; on_turn_end is
    harmless; the hook has NO close method (getattr-guard pattern)."""
    from yoker_plugin_demo import TurnCounterHook

    hook = TurnCounterHook()
    assert hook.on_user_message(None, "Hello") is None
    hook.on_turn_end(None, "response body")  # must not raise
    assert not hasattr(hook, "close")

  def test_absent_plugin_config_uses_defaults(self) -> None:
    """On a plain Config() (no bootstrap augmentation) the factory sees
    no typed config → defaults (both flags off) → opts out, fail-safe."""
    from yoker_plugin_demo import make_addendum_hook

    assert make_addendum_hook(Config()) is None


class TestDemoPluginIntegration:
  """Test end-to-end plugin loading with skill discovery."""

  def test_load_plugin_discovers_skills_from_directory(self) -> None:
    """load_plugin should discover skills from skills_dir declared in manifest."""
    from yoker.plugins import load_plugin

    plugin = load_plugin("yoker_plugin_demo")

    assert plugin is not None
    # Plugin should have loaded skills from skills/ directory
    # (not just the empty SKILLS list in __init__.py)
    assert len(plugin.skills) >= 1, (
      f"Plugin should have loaded skills from skills/ directory, "
      f"but got {len(plugin.skills)} skills. "
      f"load_plugin should check __YOKER_MANIFEST__ and call load_skills_from_package"
    )

    greeting_skill = next((s for s in plugin.skills if s.simple_name == "greeting"), None)
    assert greeting_skill is not None, (
      "greeting skill should be loaded from skills/greeting/SKILL.md"
    )
    assert greeting_skill.namespace == "yoker_plugin_demo"
    assert greeting_skill.name == "yoker_plugin_demo:greeting"

  def test_load_plugin_discovers_agents_from_directory(self) -> None:
    """load_plugin should discover agents from agents_dir declared in manifest."""
    from yoker.plugins import load_plugin

    plugin = load_plugin("yoker_plugin_demo")

    assert plugin is not None
    # Plugin should have loaded agents from agents/ directory
    assert len(plugin.agents) >= 1, (
      f"Plugin should have loaded agents from agents/ directory, "
      f"but got {len(plugin.agents)} agents. "
      f"load_plugin should check __YOKER_MANIFEST__ and call load_agents_from_package"
    )
