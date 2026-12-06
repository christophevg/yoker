"""Demo plugin manifest for Yoker.

Declares the tools, skills directory, and agents directory provided
by the demo plugin, plus the plugin's typed tool configuration class
(TODO 7.2): Yoker augments its config schema with one
``[tools.yoker_plugin_demo.<tool>]`` table per tool declared here.

Pipeline hooks (0.14.0, PH.6): the manifest also declares hook
FACTORIES — ``hooks=[...]``. Each factory is called once per agent
construction with the agent's ``Config`` and returns ONE hook object or
``None`` (the factory/opt-out pattern; a ``None`` return installs no
hook for that agent).
"""

from yoker.plugins import PluginManifest

from .hooks import (
  AddendumDemoHook,
  TurnCounterHook,
  make_addendum_hook,
  make_turn_counter_hook,
)
from .tools import DemoPluginConfig, EchoToolConfig, echo

__YOKER_MANIFEST__ = PluginManifest(
  tools=[echo],
  hooks=[make_turn_counter_hook, make_addendum_hook],
  config_class=DemoPluginConfig,
  skills_dir="skills",
  agents_dir="agents",
)

__all__ = [
  "__YOKER_MANIFEST__",
  "AddendumDemoHook",
  "DemoPluginConfig",
  "EchoToolConfig",
  "TurnCounterHook",
  "echo",
  "make_addendum_hook",
  "make_turn_counter_hook",
]
