# Using Plugins

Yoker can load tools, skills, and agents from external Python packages via the plugin system. This guide covers the complete workflow for using plugins safely.

## Overview

Plugins extend Yoker's capabilities by providing:

- **Tools** - New functions the agent can call
- **Skills** - Predefined prompts loaded via `/skill` commands
- **Agents** - Custom agent definitions
- **Pipeline hooks** - Approval-gated per-turn context contributions ([details](#pipeline-hooks))

Plugins are Python packages that declare their components through a `__YOKER_MANIFEST__` object. When you load a plugin with `--with`, Yoker discovers and registers all components the package provides.

## Enabling Plugins

**Important**: Plugins are disabled by default for security. You must explicitly enable them in your configuration.

### Step 1: Create or Update Configuration

Create a `yoker.toml` file in your project directory or home directory:

```toml
[plugins]
enabled = true
```

Without this configuration, attempting to load a plugin will show:

```
Error: Plugins are disabled. To enable, add to your config:

  [plugins]
  enabled = true
```

### Step 2: Secure File Permissions

Yoker requires configuration files to be readable only by the owner (mode `600`). This prevents other users on shared systems from reading sensitive configuration.

If your configuration file has incorrect permissions, you'll see:

```
Error: Configuration file /Users/you/yoker.toml is readable by group/other (mode 0o644). Use 'chmod 600 /Users/you/yoker.toml' to fix.
```

Fix it with:

```bash
chmod 600 yoker.toml
# or for home directory config
chmod 600 ~/.yoker.toml
```

## Loading Plugins

### Basic Usage

Install the plugin package (if not already installed), then run Yoker with `--with`:

```bash
# Using uvx (recommended for one-time use)
uvx --with pkgq yoker --with pkgq

# Or install first, then run
pip install pkgq
python -m yoker --with pkgq
```

### Multiple Plugins

Load multiple plugins by repeating the `--with` argument:

```bash
python -m yoker --with plugin-one --with plugin-two --with plugin-three
```

### Plugin Confirmation Dialog

When you load a plugin for the first time, Yoker displays a confirmation dialog:

```
╭─────────────────────────────────────────────── Plugin: pkgq ───────────────────────────────────────────────╮
│ Plugin: pkgq                                                                                               │
│                                                                                                            │
│ Tools:     pkgq:find                                                                                       │
│ Skills:    pkgq:create, pkgq:update                                                                        │
│ Agents:    (none)                                                                                          │
│                                                                                                            │
│ Plugins can execute code on your system.                                                                   │
│ Only load plugins you trust.                                                                               │
│                                                                                                            │
│ Load this plugin? [y/N]:                                                                                   │
╰────────────────────────────────────────────────────────────────────────────────────────────────────────────╯
```

**Important**: Plugins can execute arbitrary code on your system. Only load plugins from sources you trust.

Type `y` and press Enter to load the plugin, or `N` (or just Enter) to decline.

### Trusting Plugins Permanently

After accepting a plugin, Yoker shows how to trust it permanently:

```
To trust this plugin permanently, add to your yoker.toml:

  [plugins.trusted]
  pkgq = true
```

Add this to your configuration file to skip the confirmation dialog in future sessions:

```toml
[plugins]
enabled = true

[plugins.trusted]
pkgq = true
another-plugin = true
```

## Verifying Loaded Components

After Yoker starts, verify that plugin components are available.

### Check Skills

Use the `/skills` command to see all loaded skills, including those from plugins:

```
> /skills
Loaded skills:

From plugins:
  ✓ pkgq:create          - Generate a PACKAGE.md file for a Python project. Analyzes the project structure,
extracts key components, patterns, and creates agent-ready documentation.
Use when creating documentation for your own packages. (pkgq)
  ✓ pkgq:update          - Update existing package documentation for a new version.
Fetches changelog, extracts changes, and updates PACKAGE.md and HISTORY.md.
Use when planning upgrades or when new versions are released. (pkgq)

All loaded skills are available to the agent.
```

### Check Tools

Use the `/tools` command to see all available tools:

```
> /tools
Known tools:

Built-in:
  ✗ yoker:agent     - Spawn a sub-agent to perform a specific task.
  ✗ yoker:existence - Check if a file or folder exists at the given path.
  ✗ yoker:git       - Execute a Git operation on a repository.
  ✗ yoker:github    - Read-only GitHub operations via gh CLI.
  ✗ yoker:list      - List files and directories.
  ✗ yoker:make      - Execute a Makefile target.
  ✗ yoker:mkdir     - Create a directory at the given path.
  ✗ yoker:read      - Read the contents of a file.
  ✗ yoker:search    - Search for patterns in files.
  ✗ yoker:skill     - Invoke a skill by name to get its full instructions.
  ✗ yoker:sleep     - Pause execution for a number of seconds.
  ✗ yoker:update    - Update an existing file by replacing, inserting, or delet...
  ✗ yoker:webfetch  - Fetch content from a web URL.
  ✗ yoker:websearch - Search the web for information.
  ✗ yoker:write     - Write content to a file.

Plugins:
  ✗ pkgq:find       - Find Python package documentation.

Agent: default
  Allowed tools:

>
```

### Using Plugin Skills

Invoke plugin skills by name with the `/` prefix:

```
> /pkgq:create
```

Or ask the agent to use a plugin tool:

```
> Use the pkgq:find tool to look up documentation for requests
```

## Security Best Practices

### 1. Review Plugin Components

Before loading a plugin, review what it provides (shown in the confirmation dialog). Tools can execute arbitrary code, so understand what each tool does.

### 2. Trust Selectively

Only trust plugins from reputable sources. Check the plugin's:

- Source code repository
- Documentation
- Changelog
- Security policy

### 3. Use Per-Project Configuration

Create project-specific `yoker.toml` files rather than trusting all plugins globally:

```bash
# Project-specific config
./my-project/yoker.toml

# Home config for trusted plugins only
~/.yoker.toml
```

### 4. Audit Regularly

Review your trusted plugins periodically:

```bash
# Check your trusted plugins
cat ~/.yoker.toml | grep -A 10 "\[plugins.trusted\]"
```

## Configuration Reference

### Plugin Settings

```toml
[plugins]
enabled = true  # Required to load any plugins

[plugins.trusted]
# List of plugins that don't require confirmation
plugin-name = true
another-plugin = true
```

### Configuration File Locations

Yoker searches for configuration files in this order:

1. `./yoker.toml` - Current directory (highest priority)
2. `~/.yoker.toml` - User home directory
3. Built-in defaults

Use the project-local config for project-specific plugins, and the home config for plugins you use across all projects.

## Example: Using pkgq Plugin

The `pkgq` package is the first PyPI-published Yoker plugin. Here's the complete workflow:

### Install and Run

```bash
# One-time use with uvx
uvx --with pkgq yoker --with pkgq

# Or install first
pip install pkgq
python -m yoker --with pkgq
```

### First-Time Setup

1. **Enable plugins** in `yoker.toml`:

   ```toml
   [plugins]
   enabled = true
   ```

2. **Secure the file**:

   ```bash
   chmod 600 yoker.toml
   ```

3. **Load the plugin** and accept the confirmation dialog

4. **Trust permanently** (optional):

   ```toml
   [plugins.trusted]
   pkgq = true
   ```

### Available Components

After loading, `pkgq` provides:

- **Tool**: `pkgq:find` - Find Python package documentation
- **Skills**:
  - `pkgq:create` - Generate PACKAGE.md for a project
  - `pkgq:update` - Update package documentation for new versions

### Usage Examples

```
# Use the skill directly
> /pkgq:create

# Ask the agent to use the tool
> Use pkgq:find to get documentation for the requests library

# Update documentation for a new version
> /pkgq:update
```

## Developing Plugins

For information on creating your own plugins, see:

- `examples/plugins/demo/README.md` - Complete plugin development guide
- `examples/plugins/demo/` - Reference implementation

### Plugin Manifest Structure

Plugins declare components through a `PluginManifest` instance in their `__init__.py`:

```python
from yoker.plugins import PluginManifest

from .tools import echo

__YOKER_MANIFEST__ = PluginManifest(
  tools=[echo],
  skills_dir="skills",
  agents_dir="agents",
)
```

### PluginManifest Attributes

- `tools: list[Callable]` - List of functions or callable classes provided by the plugin
- `skills: list[Skill]` - List of Skill instances (or use `skills_dir` for auto-discovery)
- `agents: list[AgentDefinition]` - List of AgentDefinition instances (or use `agents_dir` for auto-discovery)
- `config_class: type | None` - Optional configuration class for plugin tools
- `skills_dir: str` - Directory name for skill files (default: "skills")
- `agents_dir: str` - Directory name for agent files (default: "agents")

### Component Discovery

When using `skills_dir` or `agents_dir`, Yoker automatically discovers:

- **Skills**: Markdown files named `SKILL.md` in `skills_dir` subdirectories
- **Agents**: Markdown files with `.md` extension in `agents_dir`

See the demo plugin at `examples/plugins/demo/` for a complete reference implementation.

## Pipeline Hooks

Plugins can attach **pipeline hooks** to every agent. A hook observes the
conversation flow and may inject short blocks of text ("contributions")
into the model's context. Hooks are declared in the plugin manifest and
are strictly opt-in and approval-gated.

### Declaring Hooks

The manifest takes a list of hook **factories** (not hook instances):

```python
from yoker.plugins import PluginManifest, PipelineHook

def make_my_hook(config) -> PipelineHook | None:
  """Called once per agent with the agent's Config."""
  return MyHook()  # or None to install no hook for this agent

__YOKER_MANIFEST__ = PluginManifest(
  tools=[echo],
  hooks=[make_my_hook],
)
```

The factory contract:

- Called once per agent construction with the agent's full `Config`
- Returns ONE hook object, or `None` to opt out (no hook installed)
- May read its plugin's typed config at `config.tools.<package>`
- All plugin factories run when the agent is constructed; a raising
  factory is isolated (logged + skipped, the plugin stays inert)

A hook implements `on_user_message(agent, message)` (required) and
optionally `on_turn_end(agent, content)` and `close()`; optional methods
are discovered via `getattr`, so a hook implements only what it needs.
`close()` is drained by `Agent.aclose()` when the agent is torn down
(session exit or release).

### The Two Lifetimes

`on_user_message` may return a list of contribution dicts — or `None`
(observation-only hooks). Yoker imposes no lifetime policy; the plugin
chooses per contribution:

- **Stored addendum** — `{"role": "user", "content": "..."}`: merged
  into the user's message BEFORE storage (raw message first, then each
  addendum, joined with a blank line). The stored transcript stays
  faithful to exactly what the model saw, and every subsequent turn
  re-sends conversation history as an exact prefix — a merged message
  is stable across turns, so prompt-cache prefixes keep matching.
- **Ephemeral block** — adds `"ephemeral": True`: submitted with the
  current turn's request only, never written to history. Rides the
  submitted view at the END of the message list. Ephemeral tokens are
  invisible to the next turn's prefix cache — best for one-shot,
  per-turn hints, not for content the model needs across turns.

Both can be returned in one call; they are gate-approved independently.
Convention: prefix plugin contributions with an identifying marker
(e.g. `<system-reminder>`-style) so the model knows it is injected
context, not user prose.

### The Approval Gate

By default every hook contribution is **approval-gated** — there are two
separate trust levels:

1. **Load-trust** (`[plugins.trusted]`): lets the plugin LOAD at all.
2. **Injection-trust** (`[plugins.hooks] auto_approve`): lets its hook
   contributions bypass the per-turn gate:

   ```toml
   [plugins.hooks]
   auto_approve = ["my_plugin"]
   ```

Untrusted contributions trigger an interactive prompt each turn
(panel **"Pipeline hook"**, `Approve pipeline hook <plugin>
(<stored|ephemeral>)? [y/N]` — `y` injects ("allowed"), `N` skips
("skipped")). Without an interactive handler (batch/unattended runs),
untrusted contributions are **dropped** — deliberately fail-safe:
unattended modes never inject plugin text silently.

### HookAppliedEvent — the Audit Trail

Every turn with hook activity emits a `HookAppliedEvent` carrying the
FULL list of contributions with a per-item `outcome` — `allowed`,
`skipped`, or `dropped` — including rejected items, and it fires even
when everything was rejected. The interactive UI renders a dim summary
line; batch mode prints one line to stderr, so a silent drop in an
unattended run is still visible in the logs.

### Seeing It Work

What is visible depends almost entirely on configuration — using the demo
plugin as example:

- Plugin load-trusted, demo flags **not** set: the observation hook is
  installed, but nothing is injected and nothing is shown.
- Demo flags set, **no** `auto_approve`: every turn shows the "Pipeline
  hook" approval panel; the dim `⟐` summary line reflects the per-turn
  outcome (`allowed`/`skipped`).
- Demo flags set **and** `auto_approve` set: no prompt — the `⟐` summary
  line (e.g. `yoker_plugin_demo: +1 addendum, +1 ephemeral`) appears
  directly.

Interactive mode shows the approval panel and the dim `⟐` one-liner;
batch mode always prints a `# Hooks:` line to stderr.

Diagnostic: hook **installation** itself logs
`pipeline_hooks_loaded count=N` at INFO level. With
`[logging] level = "INFO"` you can verify that hooks are installed
before anything is injected.

### Validation Rules

Yoker validates every returned item before it is gate-checked:

- Must be a dict with `role` `"user"` or `"system"` and non-empty string
  `content`; a `tool_calls` key is rejected
- Stored contributions must be role `"user"` (only ephemeral may be
  `"system"`)
- Validation is all-or-nothing per hook: ONE invalid item drops that
  hook's whole contribution for the turn (fail-safe, warning logged)

### Ephemeral System-Role Caveat

An ephemeral `"system"` contribution is appended at the END of the
submitted view, after the primary system prompt. Some backends mishandle
trailing system messages — prefer role `"user"` for ephemeral blocks
unless you know your backend handles them.

### Pipeline Hooks vs Host-Side Extension Points

Pipeline hooks are a **plugin-side** extension point — manifest-declared,
plugin-trust-gated, approval-gated for contributions. The constructor
kwargs `tool_args_hook`, `on_context_overflow`, and `_approval_handler`
are **host-side** — public `Agent` API used by embedding applications,
running with harness authority (e.g. `on_context_overflow` returns a
replacement *stored* message list, a power deliberately excluded from
plugin hooks). Both classes of extension point remain supported; neither
deprecates the other.

See the demo plugin (`examples/plugins/demo/`, `yoker_plugin_demo/hooks.py`)
for a working example of both lifetimes, the opt-out factory pattern,
and the approval gate.

## Troubleshooting

### Plugin Not Found

```
Error: Plugin 'plugin-name' not found
```

**Solution**: Install the plugin package before loading it:

```bash
pip install plugin-name
# or with uvx
uvx --with plugin-name yoker --with plugin-name
```

### Permission Denied on Config

```
Error: Configuration file is readable by group/other
```

**Solution**: Fix permissions:

```bash
chmod 600 yoker.toml
# or
chmod 600 ~/.yoker.toml
```

### Plugin Disabled

```
Error: Plugins are disabled
```

**Solution**: Enable plugins in your configuration:

```toml
[plugins]
enabled = true
```

### Trusted Plugin Not Loading

If a plugin you've trusted isn't loading:

1. **Check configuration location**: Ensure you're using the correct config file (project vs. home)
2. **Verify plugin installation**: `pip list | grep plugin-name`
3. **Check manifest**: The plugin must declare `__YOKER_MANIFEST__` in `__init__.py`

## Summary

The plugin workflow follows these steps:

1. **Enable plugins** in `yoker.toml` (`[plugins] enabled = true`)
2. **Secure configuration** with `chmod 600 yoker.toml`
3. **Load plugin** with `--with package-name`
4. **Review and accept** the confirmation dialog
5. **Trust permanently** (optional) in `[plugins.trusted]`
6. **Verify components** with `/skills` and `/tools`
7. **Use plugin** skills and tools in your session

Plugins extend Yoker's capabilities while maintaining security through explicit enablement and trust management. Always review plugin components before loading them, and only trust plugins from sources you trust.
