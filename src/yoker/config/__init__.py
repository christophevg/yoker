"""Configuration system for Yoker.

Uses Clevis for configuration management with:
  - Auto-generated CLI arguments from dataclass fields
  - Environment variable interpolation via TOML syntax (${VAR})
  - Config file discovery (~/.yoker.toml, ./yoker.toml)
  - Layered merging (env interpolation > CLI args > project config > user config)

Master Switch:
    The ``enabled`` field on :class:`Config` defaults to ``False``. The user
    must explicitly set ``enabled = true`` in their config file to acknowledge
    the risks of running an LLM-powered agent with filesystem, network, and
    code-execution tools. Without this, Yoker refuses to run.

Example:
    from yoker.config import Config, get_yoker_config

    # Load config with dev/test security bypass (auto-detected)
    config = get_yoker_config()

    # Load config with CLI argument support
    config = get_yoker_config(cli=True)

    # Access configuration values
    print(config.backend.ollama.model)
    print(config.tools.read.enabled)

Environment Variables:
    Environment variables can be used in TOML config files via interpolation:
        [backend.ollama]
        model = "${OLLAMA_MODEL}"
        base_url = "${OLLAMA_HOST:-http://localhost:11434}"

    Clevis processes these interpolations when loading the config.

Configuration Files:
    - User config: ~/.yoker.toml (lower priority)
    - Project config: ./yoker.toml (higher priority)

CLI Arguments:
    Clevis auto-generates CLI args from dataclass fields:
    --backend-ollama-model MODEL         Set model
    --context-session-id SESSION_ID      Set session ID
    --tools-read-enabled BOOL           Enable/disable read tool
"""

import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Literal, cast

from clevis import SecurityAction, SecurityConfig, get_config

from yoker.config.providers import (
  AnthropicConfig,
  AnthropicParameters,
  GeminiConfig,
  GeminiParameters,
  GenericConfig,
  GenericParameters,
  OllamaConfig,
  OllamaParameters,
  OpenAIConfig,
  OpenAIParameters,
  ProviderConfig,
)
from yoker.config.validators import (
  validate_choice,
  validate_directory_exists,
  validate_log_level,
  validate_non_empty_string,
  validate_non_negative_int,
  validate_positive_int,
)
from yoker.exceptions import ValidationError

if TYPE_CHECKING:
  # For the return-type annotation of get_yoker_config_with_manifest().
  # Imported lazily at runtime inside the function to avoid a config -> plugins
  # import dependency at module load time.
  from yoker.plugins.file_manifest import PluginConfig, RunConfig


def get_yoker_config(cli: bool = False, user: bool = True, project: bool = True) -> "Config":
  """Get Yoker configuration with dev/test security bypass.

  This is the recommended way to load Yoker configuration. It automatically
  detects development/testing environments and relaxes security checks.

  Security bypass is enabled when:
    - YOKER_DEV_MODE=1 environment variable is set
    - PYTEST_CURRENT_TEST is set (running tests)

  In these environments, world-writable directories and files with relaxed
  permissions are allowed (logged but not blocked).

  Args:
    cli: Whether to parse CLI arguments (default: False for library mode).
    user: Whether to load the user-level config (~/.yoker.toml).
    project: Whether to load the project-level config (./yoker.toml). With
      both ``user`` and ``project`` set to False, no config file is
      discovered at all: the returned Config holds pure defaults and the
      plugin-config bootstrap probe is skipped (no files → nothing to
      discover). Useful for hermetic tests and containers.

  Returns:
    Config object with security settings appropriate for the environment.
  """
  # Lazy import: plugin_bootstrap imports Config from this module (cycle).
  from yoker.config.plugin_bootstrap import augmented_config_class

  security: SecurityConfig | None = None
  if os.environ.get("YOKER_DEV_MODE") == "1" or os.environ.get("PYTEST_CURRENT_TEST"):
    security = SecurityConfig(
      file_permissions=SecurityAction.LOG,
      directory_permissions=SecurityAction.LOG,
    )

  # No config files → nothing to discover: skip the plugin-config bootstrap
  # probe (it has its own file-discovery cascade) and file loading entirely.
  clz = augmented_config_class(Config) if (user or project) else Config

  return get_config(clz, name="yoker", cli=cli, security=security, user=user, project=project)


@dataclass
class HarnessConfig:
  """Harness metadata configuration.

  Attributes:
    name: Human-readable name for the harness.
    version: Version string for the configuration.
  """

  name: str | None = "yoker"
  version: str | None = "1.0"
  author: str | None = None

  def __post_init__(self) -> None:
    """Validate harness configuration."""
    validate_non_empty_string(self.name, "harness.name")
    validate_non_empty_string(self.version, "harness.version")


@dataclass
class MotdConfig:
  """
  Message of the Day configuration.
  """

  title: str | None = "Yoker"
  version: str | None = None
  font: str | None = "standard"


# Known backend providers with specific config classes
KNOWN_PROVIDERS = ("ollama", "openai", "anthropic", "gemini")


@dataclass
class BackendConfig:
  """Backend provider configuration (tagged union by `provider`).

  Attributes:
    provider: Backend provider name. Can be:
      - 'ollama': Local inference server (native OllamaBackend)
      - 'openai': OpenAI GPT models (via LitellmBackend)
      - 'anthropic': Anthropic Claude models (via LitellmBackend)
      - 'gemini': Google Gemini models (via LitellmBackend)
      - Any other litellm-supported provider (e.g., 'groq', 'cohere', 'azure', 'mistral')
    ollama: Ollama-specific configuration (required when provider='ollama').
    openai: OpenAI-specific configuration (required when provider='openai').
    anthropic: Anthropic-specific configuration (required when provider='anthropic').
    gemini: Gemini-specific configuration (required when provider='gemini').

  Note:
    For known providers ('ollama', 'openai', 'anthropic', 'gemini'), the corresponding
    config attribute must be set. For unknown providers (any litellm-supported provider),
    a GenericConfig is created automatically. Litellm handles authentication and routing.
  """

  provider: str = "ollama"
  ollama: OllamaConfig = field(default_factory=OllamaConfig)
  openai: OpenAIConfig | None = None
  anthropic: AnthropicConfig | None = None
  gemini: GeminiConfig | None = None

  def __post_init__(self) -> None:
    self.validate()

  def validate(self) -> None:
    """Validate cross-field invariants.

    Known providers must have their corresponding config set; unknown
    providers (handled by litellm) use a GenericConfig at call time.
    """
    validate_non_empty_string(self.provider, "backend.provider")
    if self.provider in KNOWN_PROVIDERS:
      config = getattr(self, self.provider, None)
      if config is None:
        raise ValidationError(
          f"backend.{self.provider}", None, f"required when provider='{self.provider}'"
        )

  @property
  def config(self) -> ProviderConfig:
    """Get the active provider's config.

    Returns the config for the currently selected provider.
    For unknown providers, returns a GenericConfig with model from environment
    or defaults (model must be specified in agent definition or config).

    Returns:
      ProviderConfig for the active provider. Never None.
    """
    # Known providers have their config as an attribute
    if self.provider in KNOWN_PROVIDERS:
      # Type assertion: validation in __post_init__ guarantees non-None
      return cast(ProviderConfig, getattr(self, self.provider))

    # Unknown provider: return GenericConfig
    # Model should come from agent definition or fallback
    return GenericConfig(model="")


DEFAULT_COMPACTION_STAGES = [
  "prune_tool_results",
  "prune_thinking",
  "force_stub_tool_results",
  "cutoff",
]
"""Framework-default compaction pipeline — order = execution order.

Lives with the config schema because the ``[context.compaction]`` strategies
list is validated against these names; the pipeline runner imports it rather
than keeping its own copy.
"""


@dataclass
class PruneToolResultsConfig:
  """Thresholds for the ``prune_tool_results`` compaction stage.

  A tool result is stubbed when its body exceeds ``min_chars`` and at
  least ``min_age_turns`` completed turns follow it.
  """

  min_age_turns: int = 3
  min_chars: int = 2048

  def __post_init__(self) -> None:
    """Validate stage thresholds (0 disables the age/size gate)."""
    validate_non_negative_int(
      self.min_age_turns, "context.compaction.prune_tool_results.min_age_turns"
    )
    validate_non_negative_int(self.min_chars, "context.compaction.prune_tool_results.min_chars")


@dataclass
class PruneThinkingConfig:
  """Thresholds for the ``prune_thinking`` compaction stage."""

  min_age_turns: int = 3

  def __post_init__(self) -> None:
    """Validate stage thresholds."""
    validate_non_negative_int(self.min_age_turns, "context.compaction.prune_thinking.min_age_turns")


@dataclass
class ForceStubToolResultsConfig:
  """Thresholds for the ``force_stub_tool_results`` compaction stage.

  The recency-fenced, last content-preserving pass: stubs every tool
  result whose body exceeds ``min_chars`` and whose age is at least
  ``min_age_turns`` — the final attempt to shrink the view by flagging
  content before the destructive cutoff stage runs. The default gate of
  1 spares the IN-FLIGHT turn's results (age 0): content the model has
  not finished consuming is never stubbed, so a mid-turn overflow cannot
  destroy the tool outputs the current turn still depends on. ``0``
  restores the historical age-blind behavior.
  """

  min_chars: int = 4096
  min_age_turns: int = 1

  def __post_init__(self) -> None:
    """Validate stage thresholds (age gate 0 = age-blind, historical)."""
    validate_non_negative_int(
      self.min_chars, "context.compaction.force_stub_tool_results.min_chars"
    )
    validate_non_negative_int(
      self.min_age_turns, "context.compaction.force_stub_tool_results.min_age_turns"
    )


@dataclass
class CutoffConfig:
  """Thresholds for the ``cutoff`` compaction stage.

  Protection windows (all counted as N most-recent-first / N oldest,
  0 disables a window) around the oldest-first message drop:
    - ``protect_first_user``: first N real user messages after the
      scaffolding prefix;
    - ``protect_last_user``: last N user messages in the whole store;
    - ``protect_last_assistant``: last N plain assistant messages
      (``role=assistant`` WITHOUT ``tool_calls``);
    - ``protect_last_tool_calls``: last N tool-call units — an
      assistant ``tool_calls`` frame plus ALL its tool results,
      protected together with the frame.
  """

  protect_first_user: int = 1
  protect_last_user: int = 1
  protect_last_assistant: int = 1
  protect_last_tool_calls: int = 1

  def __post_init__(self) -> None:
    """Validate stage parameters."""
    for name in (
      "protect_first_user",
      "protect_last_user",
      "protect_last_assistant",
      "protect_last_tool_calls",
    ):
      validate_non_negative_int(getattr(self, name), f"context.compaction.cutoff.{name}")


@dataclass
class CompactionConfig:
  """Compaction pipeline configuration (TOML-only — excluded from CLI args).

  Stages run in ``strategies`` order before the message cutoff; each prunes
  cheap-to-regenerate content so the destructive cutoff stays a rare
  backstop. An empty ``strategies`` list disables compaction entirely —
  the context then grows until the provider rejects the request.
  """

  strategies: tuple[str, ...] = field(
    default_factory=lambda: tuple(DEFAULT_COMPACTION_STAGES),
    metadata={
      "help": (
        "Compaction stages in execution order; empty list disables compaction"
        " (context grows until the provider rejects the request)"
      )
    },
  )
  prune_tool_results: PruneToolResultsConfig = field(default_factory=PruneToolResultsConfig)
  prune_thinking: PruneThinkingConfig = field(default_factory=PruneThinkingConfig)
  force_stub_tool_results: ForceStubToolResultsConfig = field(
    default_factory=ForceStubToolResultsConfig
  )
  cutoff: CutoffConfig = field(default_factory=CutoffConfig)

  def __post_init__(self) -> None:
    """Validate the strategies list (known names, no duplicates; [] allowed)."""
    # TOML arrays arrive as lists; the schema stores a tuple (project
    # convention — the config writer renders tuples, not lists). Both are
    # accepted here so clevis-loaded values and hand-built configs agree.
    if not isinstance(self.strategies, list | tuple) or not all(
      isinstance(strategy, str) for strategy in self.strategies
    ):
      raise ValidationError(
        "context.compaction.strategies",
        self.strategies,
        "must be a list of stage names",
      )
    self.strategies = tuple(self.strategies)
    seen: set[str] = set()
    for stage in self.strategies:
      if stage not in DEFAULT_COMPACTION_STAGES:
        raise ValidationError(
          "context.compaction.strategies",
          stage,
          "unknown stage (known: " + ", ".join(DEFAULT_COMPACTION_STAGES) + ")",
        )
      if stage in seen:
        raise ValidationError("context.compaction.strategies", stage, "duplicate stage")
      seen.add(stage)


@dataclass
class ContextConfig:
  """Context management configuration.

  Attributes:
    manager: Context manager type ('basic_persistence', 'compaction', 'multi_tier').
    storage_path: Path to store context files.
    session_id: Session identifier ('auto' for generated).
    persist_after_turn: Whether to persist after each turn.
    files: List of file paths whose contents are embedded in the system
      context at startup. Files are loaded in order; missing files are
      silently skipped. Paths are resolved relative to the working directory
      with ``~`` expansion. Defaults to ``["./AGENTS.md"]``.
    max_tokens: Soft cap on estimated context tokens before overflow truncation
      kicks in. The size check uses last turn's ``UsageStats.input_tokens``
      when available, falling back to a char/4 heuristic. Defaults to 200_000.
    compact_ratio: Trim target as a fraction of ``max_tokens`` (hysteresis).
      The overflow still TRIGGERS at ``max_tokens``, but truncation continues
      until the estimate is under ``max_tokens * compact_ratio`` — a growing
      session then re-crosses the cap far less often, avoiding a full-price
      server reprocess of the invalidated prefix cache on every turn.
      Defaults to 0.5; 1.0 reproduces the trim-to-cap behavior exactly.
    compaction: Compaction pipeline configuration (TOML-only). Stages prune
      cheap-to-regenerate content (old tool results, old thinking) before
      the destructive message cutoff; see :class:`CompactionConfig`.
      Excluded from CLI generation — nested-table-of-tables config is
      TOML-only, like api_key fields.
  """

  manager: str = "basic_persistence"
  storage_path: str = "./context"
  session_id: str = "auto"
  persist_after_turn: bool = True
  filename: str = "{session_id}-{agent_id}"
  fresh: bool = False
  files: tuple[str, ...] = ("./AGENTS.md",)
  max_tokens: int = 200_000
  compact_ratio: float = 0.5
  compaction: CompactionConfig = field(
    default_factory=CompactionConfig,
    metadata={"cli": False, "help": "Compaction pipeline (TOML-only)"},
  )

  def __post_init__(self) -> None:
    """Validate context configuration."""
    validate_choice(
      self.manager,
      "context.manager",
      ("basic_persistence", "compaction", "multi_tier"),
    )
    validate_positive_int(self.max_tokens, "context.max_tokens")
    if not 0 < self.compact_ratio <= 1.0:
      raise ValidationError(
        "context.compact_ratio", self.compact_ratio, "must be in the range (0, 1]"
      )


@dataclass
class HandlerConfig:
  """Permission handler configuration.

  Attributes:
    mode: Handler mode ('block', 'allow', 'ask_user').
    message: Custom message for ask_user mode.
  """

  mode: str = "block"
  message: str | None = None


@dataclass
class UsageConfig:
  """Token usage logging configuration.

  Attributes:
    enabled: Whether per-API-call token usage is logged. Defaults to True —
      collection starts immediately; the records land in a local file.
    path: JSONL file usage records are appended to. Supports ``~`` expansion.
  """

  enabled: bool = True
  path: str = "~/.yoker/usage.jsonl"


# Default blocked_paths — universal denylist (HARD, no override).
# Glob patterns matched case-insensitively against the relative path from
# each containing allowed root. Matching a directory blocks it and
# everything beneath it. Also enforced internally by search/list for every
# file they traverse.
#
# Bare patterns (no "/") only match at the top level of an allowed root
# (e.g. "local" — the owner's scratch convention). Security-sensitive
# names use the "**/" prefix so they are protected at ANY depth — nested
# git worktrees, vendored repos, or a .env inside a scratch subdirectory
# are protected exactly like root-level ones.
_DEFAULT_BLOCKED_PATHS: tuple[str, ...] = (
  "**/.git",
  "**/.venv",
  "**/venv",
  "local",
  "**/.env",
  "**/.env.*",
  "**/.ssh",
  "**/.aws",
  "**/.gnupg",
  "**/credentials",
  "**/secrets",
  "**/*.pem",
  "**/*.key",
  "**/id_rsa",
  "**/id_ed25519",
  "**/*.bak",
  "**/*.old",
)


# Default blocked_write_paths — write-only denylist (SOFT in interactive
# mode, HARD in batch mode). Same glob semantics as blocked_paths.
# The "**/" prefix protects these names at ANY depth — a Makefile or
# pyproject.toml created inside a scratch subdirectory is blocked exactly
# like a root-level one. An empty tuple disables all write protections
# (explicit opt-out).
_DEFAULT_BLOCKED_WRITE_PATHS: tuple[str, ...] = (
  "**/Makefile",
  "**/GNUmakefile",
  "**/Justfile",
  "**/Taskfile.yml",
  "**/pyproject.toml",
  "**/tox.ini",
  "**/setup.py",
  "**/setup.cfg",
  "**/yoker.toml",
  "**/.git/config",
  "**/.git/hooks/*",
  "**/.github/workflows/*.yml",
  "**/uv.lock",
  "**/poetry.lock",
)


@dataclass
class PermissionsConfig:
  """Permission boundaries configuration.

  Three-layer access control, checked in order:

  1. ``filesystem_paths`` (HARD) — spatial boundary: which roots are
     accessible. Directories grant tree access; individual files grant
     single-file access. ``~`` is expanded to the user's home directory.
     The special entry ``"plugin://"`` allows read tools to access
     ``plugin://`` URLs (package resources, not filesystem paths).
  2. ``blocked_paths`` (HARD) — universal denylist: what's blocked within
     those roots. Glob patterns matched case-insensitively against the
     relative path from each containing allowed root. Matching a directory
     blocks it and everything beneath it. Also enforced internally by
     search/list for every file they traverse.
  3. ``blocked_write_paths`` (SOFT) — write-only denylist: additional
     blocks for write operations. Same glob semantics as ``blocked_paths``.
     SOFT: user can approve interactively; HARD in batch mode (fail-safe).
     An empty tuple disables all write protections (explicit opt-out).

  Attributes:
    filesystem_paths: Allowed filesystem paths (directories or individual
      files). ``~`` is expanded to the user's home directory.
    blocked_paths: Universal denylist (HARD, no override).
    blocked_write_paths: Write-only denylist (SOFT in interactive, HARD in
      batch mode).
    handlers: Permission handler configurations.
  """

  filesystem_paths: tuple[str, ...] = (".", "plugin://")
  blocked_paths: tuple[str, ...] = _DEFAULT_BLOCKED_PATHS
  blocked_write_paths: tuple[str, ...] = _DEFAULT_BLOCKED_WRITE_PATHS
  handlers: dict[str, HandlerConfig] = field(default_factory=dict)

  def __post_init__(self) -> None:
    """Validate permissions configuration."""
    if not self.filesystem_paths:
      raise ValidationError(
        "permissions.filesystem_paths",
        self.filesystem_paths,
        "must not be empty for security",
      )


@dataclass
class ToolConfig:
  """Base tool configuration.

  Attributes:
    enabled: Whether the tool is enabled.
  """

  enabled: bool = True


@dataclass
class ListToolConfig(ToolConfig):
  """List tool configuration.

  Attributes:
    max_depth: Maximum directory depth to traverse.
    max_entries: Maximum entries to return.
  """

  max_depth: int = 5
  max_entries: int = 2000

  def __post_init__(self) -> None:
    """Validate list tool configuration."""
    validate_positive_int(self.max_depth, "tools.list.max_depth")
    validate_positive_int(self.max_entries, "tools.list.max_entries")


@dataclass
class ReadToolConfig(ToolConfig):
  """Read tool configuration.

  Attributes:
    max_file_size_kb: Maximum file size in KB for reading.
  """

  max_file_size_kb: int = 500

  def __post_init__(self) -> None:
    """Validate read tool configuration."""
    validate_positive_int(self.max_file_size_kb, "tools.read.max_file_size_kb")


@dataclass
class WriteToolConfig(ToolConfig):
  """Write tool configuration.

  Attributes:
    allow_overwrite: Whether to allow overwriting files.
    max_size_kb: Maximum file size to write in KB.
  """

  allow_overwrite: bool = False
  max_size_kb: int = 1000

  def __post_init__(self) -> None:
    """Validate write tool configuration."""
    validate_positive_int(self.max_size_kb, "tools.write.max_size_kb")


@dataclass
class UpdateToolConfig(ToolConfig):
  """Update tool configuration.

  Attributes:
    max_diff_size_kb: Maximum diff size in KB.
  """

  max_diff_size_kb: int = 100

  def __post_init__(self) -> None:
    """Validate update tool configuration."""
    validate_positive_int(self.max_diff_size_kb, "tools.update.max_diff_size_kb")


@dataclass
class ContentDisplayConfig:
  """Configuration for displaying file content in tool operations.

  Attributes:
    verbosity: Verbosity level: 'silent' (no content), 'summary' (line counts),
      'content' (full content with truncation).
    max_content_lines: Maximum lines to show before truncation.
    max_content_bytes: Maximum bytes to show before truncation.
    show_diff_for_updates: Whether to show before/after for update operations.
    max_diff_lines: Maximum lines in diff display.
    max_arg_inline_chars: Maximum string length for inline argument display.
      Strings longer than this are rendered as head/tail previews.
    max_inline_args_width: Maximum total width of the inline ``key=value`` string
      (excluding tool name and timestamp). When exceeded, arguments are rendered
      as a multi-line block even if each individual value is short.
    arg_preview_head: Characters shown from the start of a long string argument.
    arg_preview_tail: Characters shown from the end of a long string argument.
    multiline_arg_threshold: Number of argument keys beyond which a multi-line
      JSON-like block is used instead of inline ``key=value`` formatting.
    preview_head_lines: Lines shown from the top when content is truncated
      using middle-collapse.
    preview_tail_lines: Lines shown from the bottom when content is truncated
      using middle-collapse.
    tool_result_preview_lines: Lines of a successful tool's result string
      shown as a preview under the ``✓ Success`` status line. 0 disables
      the preview; results whose content is rendered separately via a
      ToolContentEvent are never previewed.
  """

  verbosity: str = "summary"  # "silent", "summary", "content"
  max_content_lines: int = 50
  max_content_bytes: int = 4096
  show_diff_for_updates: bool = True
  max_diff_lines: int = 30
  max_arg_inline_chars: int = 60
  max_inline_args_width: int = 80
  arg_preview_head: int = 30
  arg_preview_tail: int = 30
  multiline_arg_threshold: int = 3
  preview_head_lines: int = 5
  preview_tail_lines: int = 5
  tool_result_preview_lines: int = 3


@dataclass
class IgnoreConfig:
  """Ignore-pattern configuration for file traversal tools (search, list).

  Controls which files and directories are excluded from search and list
  results. By default, respects ``.gitignore`` files and skips common
  build/dependency directories and dotfiles.

  Attributes:
    ignore_files: Filenames to parse for ignore patterns, walked from the
      search root upward (like git). Default: ``(".gitignore",)``.
    skip_dirs: Directory names always pruned from traversal, regardless of
      ignore files.
    skip_dotfiles: Whether to skip files/directories starting with ``.``.
    respect_ignore_files: Whether to parse and apply ignore files. When
      False, only ``skip_dirs`` and ``skip_dotfiles`` are used.
  """

  ignore_files: tuple[str, ...] = (".gitignore",)
  skip_dirs: tuple[str, ...] = (
    ".git",
    "__pycache__",
    "node_modules",
    ".venv",
    "venv",
    "build",
    "dist",
    ".mypy_cache",
    ".pytest_cache",
    "htmlcov",
    ".tox",
    ".eggs",
    ".nox",
  )
  skip_dotfiles: bool = True
  respect_ignore_files: bool = True


@dataclass
class SearchToolConfig(ToolConfig):
  """Search tool configuration.

  Attributes:
    max_regex_complexity: Maximum regex complexity level.
    max_results: Maximum search results to return.
    timeout_ms: Search timeout in milliseconds.
    max_output_kb: Maximum serialized result size in KB. Enforced as a
      graceful in-tool byte budget (truncated matches + hint, see
      ``yoker.builtin.search``) AND as a hard backstop centrally
      (``_enforce_output_limit``, same as make/github).
  """

  max_regex_complexity: str = "medium"
  max_results: int = 500
  timeout_ms: int = 10000
  max_output_kb: int = 50

  def __post_init__(self) -> None:
    """Validate search tool configuration."""
    validate_positive_int(self.max_results, "tools.search.max_results")
    validate_positive_int(self.timeout_ms, "tools.search.timeout_ms")
    validate_positive_int(self.max_output_kb, "tools.search.max_output_kb")


@dataclass
class AgentToolConfig(ToolConfig):
  """Agent tool configuration.

  The idle-timeout configuration has moved to
  :class:`AgentConfig.timeout_seconds` — it is now an agent-level
  concern, not a tool-level concern.
  """

  def __post_init__(self) -> None:
    """Validate agent tool configuration."""
    pass


# Valid Makefile target names for the make tool: used both for tool-side
# target validation (yoker.builtin.make aliases this as _TARGET_RE) and for
# validating allowed_env_vars keys. '/' is allowed — path-style targets
# (docs/html) are valid GNU make targets. The first char is restricted to
# alnum to reject leading dashes (flag injection: --eval, -C, -j).
MAKE_TARGET_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._%+\-/]*$")


@dataclass
class GitToolConfig(ToolConfig):
  """Git tool configuration.

  Secure-by-default: all commands are in ``allowed_commands`` but only
  read-only operations are in ``auto_permission`` (auto-approved without
  user confirmation). Operations in ``allowed_commands`` but not in
  ``auto_permission`` require interactive approval via the
  ``_approval_handler`` (wired in interactive mode by
  :func:`yoker.cli.chat._wire_approval_handler`). In batch mode
  (no handler wired), they are blocked — fail-safe.

  To enable autonomous commits in a trusted workflow, add ``"commit"``
  (and/or ``"push"``) to ``auto_permission`` in ``yoker.toml``:

  .. code-block:: toml

      [tools.git]
      auto_permission = ["status", "log", "diff", "branch", "show", "commit"]

  Attributes:
    allowed_commands: All git commands the tool may execute.
    auto_permission: Subset that is auto-approved without asking.
      Defaults to read-only operations only.
  """

  allowed_commands: tuple[str, ...] = (
    "status",
    "log",
    "diff",
    "branch",
    "show",
    "add",
    "commit",
    "push",
    "checkout",
    "rm",
    "pull",
    "rebase",
    "tag",
  )
  auto_permission: tuple[str, ...] = (
    "status",
    "log",
    "diff",
    "branch",
    "show",
    "add",
    "rm",
    "pull",
    "tag",
  )


@dataclass
class MakeToolConfig(ToolConfig):
  """Make tool configuration.

  Attributes:
    timeout_ms: Default timeout in milliseconds.
    max_output_kb: Maximum output size in KB (default 20). Enforced centrally
      in _execute_tool after post_filter is applied. If the (filtered) output
      exceeds this limit, an error is returned instead of silent truncation.
      Use specific post_filter patterns to keep output well under this limit.
    allowed_env_vars: Per-target allowlist of env var names. Keys are
      Makefile target names; values are the env var names that target is
      permitted to receive. Targets not in the dict deny all env vars
      (deny-by-default). Empty dict = all env vars denied for all targets.
    max_env_var_bytes: Maximum byte size per env var value.
  """

  timeout_ms: int = 300000
  max_output_kb: int = 20
  allowed_env_vars: dict[str, tuple[str, ...]] = field(default_factory=dict)
  max_env_var_bytes: int = 4096

  def __post_init__(self) -> None:
    """Validate make tool configuration."""
    validate_positive_int(self.timeout_ms, "tools.make.timeout_ms")
    validate_positive_int(self.max_output_kb, "tools.make.max_output_kb")
    validate_positive_int(self.max_env_var_bytes, "tools.make.max_env_var_bytes")
    for target in self.allowed_env_vars:
      if not MAKE_TARGET_RE.fullmatch(target):
        raise ValidationError(
          "tools.make.allowed_env_vars",
          target,
          f"invalid target name key: {target!r}",
        )


@dataclass
class GitHubToolConfig(ToolConfig):
  """GitHub tool configuration.

  Attributes:
    allowed_operations: Operations the agent is permitted to run. This is the
      subcommand-blocking security boundary. Defaults to the full read-only
      MVP set. Operations in the fixed enum but not in this list are
      rejected. Write operations (``pr_create``, ``pr_comment``,
      ``pr_ready``, ``pr_draft``, ``pr_edit``, ``release_create``,
      ``issue_create``, ``issue_comment``, ``issue_edit``,
      ``label_create``) are in the enum
      but NOT in the
      default allowlist — the config owner must
      explicitly add them to enable write operations. An empty list
      disables the tool effectively (when combined with ``enabled = true``;
      setting ``enabled = false`` is the cleaner off-switch).
    timeout_ms: Default per-call timeout in milliseconds.
    max_results: Upper bound for the ``limit`` parameter on list operations.
    require_explicit_repo: If True, the ``repo`` parameter is required (gh
      auto-detection from git remote is disabled).
    max_output_kb: Maximum output size in KB (default 20). Enforced centrally
      in _execute_tool after post_filter is applied. If the (filtered) output
      exceeds this limit, an error is returned instead of silent truncation.
      Use specific post_filter patterns to keep output well under this limit.

  To enable write operations (PR creation, release creation), add them to
  ``allowed_operations`` in ``yoker.toml``:

  .. code-block:: toml

      [tools.github]
      allowed_operations = [
        "repo_view", "issue_list", "issue_view", "pr_list", "pr_view",
        "pr_reviews", "pr_comments",
        "workflow_list", "workflow_view", "workflow_logs",
        "release_list", "release_view",
        "pr_create", "pr_comment", "pr_ready", "pr_draft", "pr_edit", "release_create",
        "issue_create", "issue_comment", "issue_edit", "label_create"
      ]
  """

  allowed_operations: tuple[str, ...] = (
    "repo_view",
    "issue_list",
    "issue_view",
    "pr_list",
    "pr_view",
    "pr_reviews",
    "pr_comments",
    "workflow_list",
    "workflow_view",
    "workflow_logs",
    "release_list",
    "release_view",
  )
  timeout_ms: int = 30000
  max_results: int = 100
  require_explicit_repo: bool = False
  max_output_kb: int = 20

  def __post_init__(self) -> None:
    """Validate GitHub tool configuration."""
    # Lazy: yoker.builtin.github imports GitHubToolConfig at module load.
    from yoker.builtin.github import _GITHUB_OPERATIONS

    validate_positive_int(self.timeout_ms, "tools.github.timeout_ms")
    validate_positive_int(self.max_results, "tools.github.max_results")
    validate_positive_int(self.max_output_kb, "tools.github.max_output_kb")
    for op in self.allowed_operations:
      if op not in _GITHUB_OPERATIONS:
        raise ValidationError(
          "tools.github.allowed_operations",
          op,
          f"unknown github operation; allowed: {sorted(_GITHUB_OPERATIONS)}",
        )


@dataclass
class MkdirToolConfig(ToolConfig):
  """Mkdir tool configuration.

  Attributes:
    max_depth: Maximum directory depth from allowed root.
  """

  max_depth: int = 20


@dataclass
class FileToolConfig(ToolConfig):
  """File tool configuration.

  Attributes:
    enabled: Whether the file tool is enabled.
  """

  pass  # Inherits enabled: bool = True from ToolConfig


@dataclass
class ExistenceToolConfig(ToolConfig):
  """Existence tool configuration.

  Attributes:
    enabled: Whether the existence tool is enabled.
  """

  pass  # Inherits enabled: bool = True from ToolConfig


@dataclass
class SkillToolConfig(ToolConfig):
  """Skill tool configuration.

  Attributes:
    enabled: Whether the skill tool is enabled.
  """

  pass  # Inherits enabled: bool = True from ToolConfig


@dataclass
class NotifyToolConfig(ToolConfig):
  """Notify tool configuration.

  Attributes:
    enabled: Whether the notify tool is enabled.
  """

  pass  # Inherits enabled: bool = True from ToolConfig


@dataclass
class WebSearchToolConfig(ToolConfig):
  """Web search tool configuration.

  Attributes:
    backend: Backend to use ("ollama" or "local").
    max_results: Maximum results per search.
    max_query_length: Maximum query string length.
    timeout_seconds: Search timeout in seconds.
    requests_per_minute: Rate limit per minute (0 = unlimited).
    requests_per_hour: Rate limit per hour (0 = unlimited).
    domain_allowlist: Domains to allow (empty = all allowed).
    domain_blocklist: Domains to block (empty = none blocked).
    block_private_cidrs: Whether to block private IP ranges.
    max_output_kb: Maximum serialized result size in KB. Enforced as a
      graceful in-tool byte budget (truncated results + hint, see
      ``yoker.builtin.websearch``) AND as a hard backstop centrally
      (``_enforce_output_limit``, same as make/github/search). Backstop
      motivation: Ollama web_search has been observed to return full-page
      content per "snippet" (300KB+ per hit), which can dwarf a whole
      context window.
  """

  backend: str = "ollama"
  max_results: int = 10
  max_query_length: int = 500
  timeout_seconds: int = 30
  requests_per_minute: int = 60
  requests_per_hour: int = 1000
  domain_allowlist: tuple[str, ...] = ()
  domain_blocklist: tuple[str, ...] = ()
  block_private_cidrs: bool = True
  max_output_kb: int = 50

  def __post_init__(self) -> None:
    """Validate web search tool configuration."""
    validate_positive_int(self.max_output_kb, "tools.websearch.max_output_kb")


@dataclass
class WebFetchToolConfig(ToolConfig):
  """Web fetch tool configuration.

  Attributes:
    backend: Backend to use ("ollama" or "local").
    timeout_seconds: Fetch timeout in seconds.
    max_size_kb: Maximum content size in KB.
    max_redirects: Maximum redirect hops to follow.
    content_type: Default output format ("markdown", "text", "html").
    domain_allowlist: Domains to allow (empty = all allowed).
    domain_blocklist: Domains to block (empty = none blocked).
    block_private_cidrs: Whether to block private IP ranges.
    block_metadata_endpoints: Whether to block cloud metadata IPs.
    require_https: Whether to require HTTPS (block HTTP).
    follow_redirects: Whether to follow redirects.
    validate_redirects: Whether to revalidate each redirect URL.
  """

  backend: str = "ollama"
  timeout_seconds: int = 30
  max_size_kb: int = 2048
  max_redirects: int = 5
  content_type: str = "markdown"
  domain_allowlist: tuple[str, ...] = ()
  domain_blocklist: tuple[str, ...] = ()
  block_private_cidrs: bool = True
  block_metadata_endpoints: bool = True
  require_https: bool = True
  follow_redirects: bool = True
  validate_redirects: bool = True


@dataclass
class ToolsConfig:
  """All tool configurations.

  Attributes:
    list: List tool config.
    read: Read tool config.
    write: Write tool config.
    update: Update tool config.
    search: Search tool config.
    agent: Agent tool config.
    git: Git tool config.
    mkdir: Mkdir tool config.
    existence: Existence tool config.
    websearch: Web search tool config.
    webfetch: Web fetch tool config.
    skill: Skill tool config.
    make: Make tool config.
    github: GitHub tool config.
    file: File tool config.
    notify: Notify tool config.
  """

  list: ListToolConfig = field(default_factory=ListToolConfig)
  read: ReadToolConfig = field(default_factory=ReadToolConfig)
  write: WriteToolConfig = field(default_factory=WriteToolConfig)
  update: UpdateToolConfig = field(default_factory=UpdateToolConfig)
  search: SearchToolConfig = field(default_factory=SearchToolConfig)
  agent: AgentToolConfig = field(default_factory=AgentToolConfig)
  git: GitToolConfig = field(default_factory=GitToolConfig)
  mkdir: MkdirToolConfig = field(default_factory=MkdirToolConfig)
  existence: ExistenceToolConfig = field(default_factory=ExistenceToolConfig)
  websearch: WebSearchToolConfig = field(default_factory=WebSearchToolConfig)
  webfetch: WebFetchToolConfig = field(default_factory=WebFetchToolConfig)
  skill: SkillToolConfig = field(default_factory=SkillToolConfig)
  make: MakeToolConfig = field(default_factory=MakeToolConfig)
  github: GitHubToolConfig = field(default_factory=GitHubToolConfig)
  file: FileToolConfig = field(default_factory=FileToolConfig)
  notify: NotifyToolConfig = field(default_factory=NotifyToolConfig)

  def __getitem__(self, name: str) -> ToolConfig:
    return cast(ToolConfig, getattr(self, name))


@dataclass
class ToolsSharedConfig:
  """Shared tool configurations.

  Attributes:
    content_display: Content display configuration for write/update tools.
    ignore: Ignore-pattern configuration for file traversal tools
      (search, list).
  """

  content_display: ContentDisplayConfig = field(default_factory=ContentDisplayConfig)
  ignore: IgnoreConfig = field(default_factory=IgnoreConfig)


DirectoriesConfig = "dict[str, str] | tuple[str, ...]"
"""Type for the ``directories`` field on AgentsConfig and SkillsConfig.

Accepts either:
- A list/tuple of paths (backward compatible). The leaf folder name is used
  as the namespace for agents/skills in each path.
- A dict mapping namespace → path. The key is used as the namespace,
  giving explicit control over the namespace name.

In TOML, the dict form is expressed as a sub-table:

    [agents.directories]
    c3 = "../c3/agents"

    [skills.directories]
    c3 = "../c3/skills"

The list form remains supported:

    [agents]
    directories = ["../c3/agents"]
"""


def _iter_directories(
  directories: "dict[str, str] | tuple[str, ...]",
) -> tuple[tuple[str, str], ...]:
  """Yield (namespace, path) pairs from a directories config value.

  For the list form, the namespace defaults to the leaf folder name
  (``Path(path).name``). For the dict form, the key is the namespace.

  Args:
    directories: Either a list of paths or a dict mapping namespace → path.

  Returns:
    Tuple of (namespace, path) pairs.
  """
  if isinstance(directories, dict):
    return tuple(directories.items())
  return tuple((Path(d).name, d) for d in directories)


@dataclass
class AgentsConfig:
  """Agent definition settings.

  Attributes:
    directories: Directories containing agent definition files. Accepts a
      list of paths (namespace = leaf folder name) or a dict mapping
      namespace → path for explicit namespace control.
    definition: Path to a specific agent definition file.
  """

  directories: dict[str, str] | tuple[str, ...] = ()
  definition: str = ""

  def __post_init__(self) -> None:
    """Validate agents configuration."""
    for _namespace, directory in _iter_directories(self.directories):
      validate_directory_exists(directory, "agents.directories")

  def iter_directories(self) -> tuple[tuple[str, str], ...]:
    """Yield (namespace, path) pairs for each configured directory.

    For the list form, the namespace is the leaf folder name.
    For the dict form, the key is the namespace.
    """
    return _iter_directories(self.directories)


@dataclass
class SkillsConfig:
  """Skills configuration.

  Attributes:
    directories: Directories containing skill definition files. Accepts a
      list of paths (namespace = leaf folder name) or a dict mapping
      namespace → path for explicit namespace control.
    discovery: Whether to show skill discovery block on startup.
  """

  directories: dict[str, str] | tuple[str, ...] = ()
  discovery: bool = True

  def iter_directories(self) -> tuple[tuple[str, str], ...]:
    """Yield (namespace, path) pairs for each configured directory.

    For the list form, the namespace is the leaf folder name.
    For the dict form, the key is the namespace.
    """
    return _iter_directories(self.directories)


@dataclass
class HooksConfig:
  """Pipeline-hook contribution trust.

  Attributes:
    auto_approve: Plugin package names whose contributions bypass the
      per-turn user confirmation. Default: empty — every plugin's
      contributions are confirmed interactively (or dropped in batch).
  """

  auto_approve: tuple[str, ...] = field(default_factory=tuple)


@dataclass
class PluginsConfig:
  """Plugin configuration.

  Attributes:
    enabled: Whether plugins are enabled globally. Default: False.
    packages: List of plugin packages to load (e.g., ["pkgq", "c3"]).
    trusted: Dictionary of trusted plugin names. Key is package name, value is True.
    hooks: Pipeline-hook contribution trust (injection-trust — which plugins'
      hook contributions bypass the per-turn approval gate; separate from
      ``trusted`` load-trust, which gates whether plugin code loads at all).
  """

  enabled: bool = field(default=False, metadata={"help": "Whether plugins are enabled globally"})
  packages: tuple[str, ...] = field(
    default=(), metadata={"help": "Plugin packages to load (e.g. pkgq, c3)"}
  )
  trusted: dict[str, bool] = field(default_factory=dict)
  hooks: HooksConfig = field(default_factory=HooksConfig)


@dataclass
class LoggingConfig:
  """Logging configuration.

  Attributes:
    level: Log level (DEBUG, INFO, WARNING, ERROR, CRITICAL).
    format: Log format ('json' or 'text').
    file: Optional file path for log output.
    include_tool_calls: Whether to include tool calls in logs.
    include_permission_checks: Whether to include permission checks in logs.
  """

  level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "WARNING"
  format: Literal["json", "text"] = "text"
  file: str | None = None
  include_tool_calls: bool = True
  include_permission_checks: bool = True
  timestamp_format_string: str = "iso"

  def __post_init__(self) -> None:
    """Validate logging configuration."""
    validate_log_level(self.level, "logging.level")
    validate_choice(self.format, "logging.format", ("json", "text"))


@dataclass
class UIConfig:
  """UI layer configuration.

  Attributes:
    mode: UI mode ('interactive' or 'batch').
    show_thinking: Whether to display thinking output.
    show_tool_calls: Whether to display tool call information.
    show_stats: Whether to display turn statistics.
  """

  mode: str = field(
    default="interactive",
    metadata={"help": "UI mode ('interactive' or 'batch')"},
  )
  show_thinking: bool = field(default=True, metadata={"help": "Display thinking output"})
  show_tool_calls: bool = field(default=True, metadata={"help": "Display tool call information"})
  show_stats: bool = field(default=True, metadata={"help": "Display turn statistics"})

  def __post_init__(self) -> None:
    """Validate UI configuration."""
    validate_choice(self.mode, "ui.mode", ("interactive", "batch"))


@dataclass
class AgentConfig:
  """Agent runtime configuration.

  Applies to every :class:`yoker.core.Agent` — whether used standalone
  or within a :class:`yoker.session.Session`.

  Attributes:
    name: Agent definition name or path. Resolved at construction time
      to locate the agent definition (file path or registry name).
    timeout_seconds: Idle-timeout in seconds. When an agent has not
      received any activity (LLM data, tool execution) for this many
      consecutive seconds, the idle watchdog cancels the in-flight
      processing and emits a :class:`TimeoutEvent`. Awaiting user
      approval does not count as idle time.
    max_consecutive_tool_failures: Number of consecutive failed tool
      calls after which the tool loop injects a one-time system-side
      escalation note telling the model to stop retrying the same
      approach. Reset on every successful tool call; the note can fire
      again only after the counter has reset and re-climbed to the
      threshold. ``0`` disables the escalation entirely.
  """

  name: str = ""
  timeout_seconds: int = 600
  max_consecutive_tool_failures: int = 3

  def __post_init__(self) -> None:
    """Validate agent configuration."""
    validate_positive_int(self.timeout_seconds, "agent.timeout_seconds")
    validate_non_negative_int(
      self.max_consecutive_tool_failures, "agent.max_consecutive_tool_failures"
    )


@dataclass
class SessionConfig:
  """Session configuration.

  A :class:`Session` manages a team of agents: lifecycle, registry,
  recursion depth, event aggregation, and inter-agent messaging.

  Attributes:
    max_agents: Hard cap on concurrent agents in a session.
    event_aggregation: Whether sub-agent events are aggregated to session
      handlers.
  """

  max_agents: int = 10
  event_aggregation: bool = True

  def __post_init__(self) -> None:
    """Validate session configuration."""
    validate_positive_int(self.max_agents, "session.max_agents")


@dataclass
class Config:
  """Root configuration container.

  Attributes:
    enabled: Master switch. When ``False`` (the default), Yoker refuses to
      run. The user must explicitly set ``enabled = true`` in their config
      file to acknowledge the risks of running an LLM-powered agent with
      filesystem, network, and code-execution tools.
    agent: Agent runtime configuration (definition name, idle-timeout).
    harness: Harness metadata.
    backend: Backend provider configuration.
    context: Context management configuration.
    usage: Token usage logging configuration.
    permissions: Permission boundaries.
    tools: Tool configurations.
    agents: Agent definition settings.
    skills: Skills configuration.
    plugins: Plugin configuration.
    logging: Logging configuration.
    ui: UI layer configuration.
    session: Session configuration.
  """

  enabled: bool = field(
    default=False,
    metadata={
      "help": (
        "Master switch — set to true to acknowledge the risks of running "
        "an LLM-powered agent with filesystem, network, and code-execution tools"
      ),
    },
  )

  agent: AgentConfig = field(default_factory=AgentConfig)

  harness: HarnessConfig = field(default_factory=HarnessConfig)
  motd: MotdConfig = field(default_factory=MotdConfig)
  backend: BackendConfig = field(default_factory=BackendConfig)
  context: ContextConfig = field(default_factory=ContextConfig)
  usage: UsageConfig = field(default_factory=UsageConfig)
  permissions: PermissionsConfig = field(default_factory=PermissionsConfig)
  tools: ToolsConfig = field(default_factory=ToolsConfig)
  tools_shared: ToolsSharedConfig = field(default_factory=ToolsSharedConfig)
  agents: AgentsConfig = field(default_factory=AgentsConfig)
  skills: SkillsConfig = field(default_factory=SkillsConfig)
  plugins: PluginsConfig = field(default_factory=PluginsConfig)
  logging: LoggingConfig = field(default_factory=LoggingConfig)
  ui: UIConfig = field(default_factory=UIConfig)
  session: SessionConfig = field(default_factory=SessionConfig)


def get_yoker_config_with_manifest(
  manifest_path: Path | None,
  cli: bool = False,
) -> tuple["Config", "RunConfig", "PluginConfig"]:
  """Load Yoker configuration with a manifest override layer applied.

  Implements the configuration cascade::

      dataclass defaults
        -> user TOML (~/.yoker.toml)
        -> project TOML (./yoker.toml)
        -> manifest overrides (<source>/agent.toml)
        -> CLI arguments (highest priority)

  The manifest is a generic config-override layer: any :class:`Config` field
  can be overridden from ``agent.toml``. ``[run]`` and ``[plugin]`` sections
  are extracted separately and returned alongside the merged config.

  Args:
    manifest_path: Path to the ``agent.toml`` file. If ``None`` or the file
      does not exist, falls back to :func:`get_yoker_config` (no manifest
      layer) and returns empty run/plugin configs.
    cli: Whether to parse CLI arguments (highest-priority override layer).

  Returns:
    A ``(config, run_config, plugin_config)`` tuple where ``config`` is the
    merged :class:`Config`, ``run_config`` is the ``[run]`` section, and
    ``plugin_config`` is the ``[plugin]`` section.

  Raises:
    PluginError: If the manifest exists but is malformed.
  """
  # Lazy import: plugin_bootstrap imports Config from this module (cycle).
  from clevis import build_default_cascade, get_config

  from yoker.config.plugin_bootstrap import augmented_config_class
  from yoker.plugins.file_manifest import (
    PluginConfig,
    RunConfig,
    load_file_manifest,
  )

  # Security: mirror get_yoker_config's dev/test bypass.
  security: SecurityConfig | None = None
  if os.environ.get("YOKER_DEV_MODE") == "1" or os.environ.get("PYTEST_CURRENT_TEST"):
    security = SecurityConfig(
      file_permissions=SecurityAction.LOG,
      directory_permissions=SecurityAction.LOG,
    )

  # Build the cascade: user TOML → project TOML → manifest overrides.
  # CLI args are applied by get_config on top (highest priority).
  cascade = build_default_cascade("yoker", security)

  run_config = RunConfig()
  plugin_config = PluginConfig()
  if manifest_path is not None:
    manifest = load_file_manifest(manifest_path)
    if manifest is not None:
      run_config = manifest.run_config
      plugin_config = manifest.plugin_config
      overrides = manifest.config_overrides
      cascade = cascade + [lambda: overrides]

  config = get_config(augmented_config_class(Config), name="yoker", cascade=cascade, cli=cli)
  return config, run_config, plugin_config


__all__ = [
  # Configuration classes
  "Config",
  "HarnessConfig",
  "BackendConfig",
  # Provider configuration classes (from providers.py)
  "OllamaConfig",
  "OllamaParameters",
  "OpenAIConfig",
  "OpenAIParameters",
  "AnthropicConfig",
  "AnthropicParameters",
  "GeminiConfig",
  "GeminiParameters",
  "GenericConfig",
  "GenericParameters",
  "ProviderConfig",
  # Other configuration classes
  "ContextConfig",
  "CompactionConfig",
  "PruneToolResultsConfig",
  "PruneThinkingConfig",
  "CutoffConfig",
  "HandlerConfig",
  "PermissionsConfig",
  "ToolConfig",
  "ListToolConfig",
  "ReadToolConfig",
  "WriteToolConfig",
  "UpdateToolConfig",
  "SearchToolConfig",
  "AgentToolConfig",
  "GitToolConfig",
  "MakeToolConfig",
  "GitHubToolConfig",
  "MkdirToolConfig",
  "FileToolConfig",
  "ExistenceToolConfig",
  "WebSearchToolConfig",
  "WebFetchToolConfig",
  "ContentDisplayConfig",
  "IgnoreConfig",
  "SkillToolConfig",
  "ToolsConfig",
  # Module-level constants
  "MAKE_TARGET_RE",
  "AgentsConfig",
  "SkillsConfig",
  "PluginsConfig",
  "LoggingConfig",
  "UIConfig",
  "SessionConfig",
  # Constants
  "KNOWN_PROVIDERS",
  # Helper function
  "get_yoker_config",
  "get_yoker_config_with_manifest",
]
