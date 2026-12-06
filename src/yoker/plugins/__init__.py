"""Plugin system for Yoker.

Enables Python packages to provide tools, skills, and agents to yoker
via a standard plugin discovery and registration mechanism.

Key Components:
  - PluginManifest: Dataclass for declaring plugin components
  - PluginComponents: Container for loaded plugin components
  - load_plugin(): Load plugin from Python package
  - load_plugins(): Single entry point — yields clean PluginComponents
    after global-enabled and per-plugin security gating. Registries
    consume the output via their ``register_plugin_*`` methods.

Registries own registration:
  - ToolRegistry.register_plugin_tools(plugins, config)
  - SkillRegistry.register_plugin_skills(plugins)
  - AgentRegistry.register_plugin_agents(config, extra_plugins)
"""

from typing import TYPE_CHECKING, Any

from yoker.plugins.file_manifest import (
  FileManifestResult,
  PluginConfig,
  RunConfig,
  load_file_manifest,
)
from yoker.plugins.loader import (
  PluginComponents,
  load_agents_from_package,
  load_plugin,
  load_plugins,
  load_skills_from_package,
)
from yoker.plugins.manifest import PluginManifest
from yoker.plugins.security import (
  check_plugin_allowed,
  confirm_plugin,
  is_trusted,
  reset_session_trusted,
  warn_plugins_disabled,
)

if TYPE_CHECKING:
  # ``PipelineHook`` lives in :mod:`yoker.core.hooks` (the pipeline layer) and
  # is re-exported here for plugin-author convenience:
  # ``from yoker.plugins import PipelineHook``. The re-export is LAZY (PEP 562
  # module ``__getattr__`` below): ``yoker.plugins`` is imported by
  # ``yoker.core`` at module load, so an eager ``from yoker.core.hooks import
  # PipelineHook`` at package level would re-enter the partially initialized
  # ``yoker.core``/``yoker.agents`` chain during ``import yoker`` (import
  # cycle). Deferring to attribute-access time keeps the public surface
  # identical with no import-time edge.
  from yoker.core.hooks import PipelineHook  # noqa: F401

__all__ = [
  # Manifest
  "PluginManifest",
  # Pipeline hooks (lazy re-export — resolved via module __getattr__)
  "PipelineHook",
  # File-based manifest (agent.toml)
  "FileManifestResult",
  "PluginConfig",
  "RunConfig",
  "load_file_manifest",
  # Loader
  "PluginComponents",
  "load_plugin",
  "load_plugins",
  "load_skills_from_package",
  "load_agents_from_package",
  # Security
  "is_trusted",
  "confirm_plugin",
  "check_plugin_allowed",
  "reset_session_trusted",
  "warn_plugins_disabled",
]


def __getattr__(name: str) -> Any:
  """Lazily resolve deferred re-exports (PEP 562).

  ``PipelineHook`` is defined in :mod:`yoker.core.hooks` and importable from
  here as ``from yoker.plugins import PipelineHook``. The import happens at
  attribute-access time (not package-import time) to avoid the
  ``yoker.plugins`` ← ``yoker.core`` import cycle described above.
  """
  if name == "PipelineHook":
    from yoker.core.hooks import PipelineHook as _PipelineHook

    return _PipelineHook
  raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
