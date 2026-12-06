# Demo Plugin for Yoker

This is a demonstration plugin for the Yoker plugin system. It shows how to create a plugin that provides tools, skills, and agents — including a typed tool configuration class (`config_class`, TODO 7.2).

## Components

### 1. Echo Tool

A simple tool that echoes back input messages with a prefix. The prefix
comes from the plugin's typed configuration (see
[Plugin tool configuration](#plugin-tool-configuration) below): tools that
declare a `ctx: ToolContext` parameter receive the plugin's top-level
config instance as `ctx.config` and navigate their own hierarchy.

```python
from yoker.tools import ToolRegistry
from yoker_plugin_demo.tools import echo

registry = ToolRegistry()
registry.register(echo)
```

### 2. Greeting Skill

A skill that provides friendly greetings.

Location: `yoker_plugin_demo/skills/greeting/SKILL.md`

### 3. Demo Agent

A demonstration agent definition.

Location: `yoker_plugin_demo/agents/demo.md`

## Plugin tool configuration

The manifest declares `config_class=DemoPluginConfig` — a `ToolConfig`
subclass with one field per tool. Yoker augments its config schema at load
time, so users configure the tool in `yoker.toml`:

```toml
[tools.yoker_plugin_demo.echo]
prefix = "Custom: "    # default "Echo: " preserves the classic output
```

The plugin-root class also carries `enabled` (from the `ToolConfig` base):
`[tools.yoker_plugin_demo] enabled = false` drops all of the plugin's
tools; `[tools.yoker_plugin_demo.echo] enabled = false` drops just the
echo tool (per-tool `enabled` is honored because `DemoPluginConfig`
happens to expose a tool-named `ToolConfig` field — a convention the
harness does not impose).

## Pipeline hooks

The manifest also declares hook **factories** (`hooks=[...]`, 0.14.0):
Yoker calls each factory once per agent construction with the agent's
`Config` and installs the returned hook. A factory may return `None` to
opt out — the demo uses exactly that pattern:

- `make_turn_counter_hook` → `TurnCounterHook`, installed unconditionally
  (observation-only: logs each prompt's length and each response's
  length; contributes nothing — it never returns contributions, and has
  no `close` method, demonstrating the optional-method dispatch).
- `make_addendum_hook` → `AddendumDemoHook` or `None` — installed only
  when at least one demo flag is enabled in the plugin config. It
  contributes a **stored** addendum (appended to the user's message and
  kept in history) and, behind its second flag, an **ephemeral**
  view-only block (submitted with the turn's request only, never
  stored). All demo content carries `<demo-addendum>` / `<demo-ephemeral>`
  markers so it cannot be confused with real conversation.

### Enabling

```toml
# yoker.toml — load-trust the plugin and enable the demo flags
[plugins]
enabled = true

[plugins.trusted]
yoker_plugin_demo = true          # required to LOAD the plugin at all

[tools.yoker_plugin_demo]
demo_addendum = true              # stored addendum contribution
demo_ephemeral = true             # ephemeral view-only block
```

By default the demo is load-trusted but **not** hook-approved, so every
turn you see the approval gate: before the addendum is injected, the UI
shows a **"Pipeline hook"** panel and prompts

```
Approve pipeline hook yoker_plugin_demo (stored)? [y/N]
```

Answering `y` injects the contribution for this turn (`allowed`);
`N` skips it for this turn (`skipped`); when running without an
interactive handler (e.g. batch mode), untrusted hook contributions are
**dropped** — fail-safe. The gate decision is per turn and never
persisted.

### Trusting the hook without prompting

To auto-approve a plugin's hook contributions (no per-turn prompt):

```toml
[plugins.hooks]
auto_approve = ["yoker_plugin_demo"]
```

`[plugins.hooks] auto_approve` is separate from `[plugins.trusted]`:
load-trust lets the plugin run at all; injection-trust lets its hook
contributions bypass the per-turn gate. The observation hook needs no
approval — it contributes nothing.

### What you see per configuration

Depending on how the plugin is set up, hook feedback ranges from invisible
to a per-turn approval panel:

| Configuration | What you see |
|---------------|--------------|
| Load-trusted, **no** `[tools.yoker_plugin_demo]` flags | Plugin loads and the observation hook is installed, but **nothing visible** — its logs are INFO level; set `[logging] level = "INFO"` to see them. |
| Demo flags set, **no** `auto_approve` | Every turn shows the **"Pipeline hook"** approval panel (`y`/`N`); the answer is reflected in the `⟐` summary line (`allowed`/`skipped`). |
| Demo flags set **and** `auto_approve` set | No prompt — `⟐ yoker_plugin_demo: +1 addendum, +1 ephemeral` appears directly. This is the auto-approve path: adding `auto_approve` is what removes the panel. |

## Structure

```
examples/plugins/demo/
  pyproject.toml          # Package configuration
  README.md               # This file
  yoker_plugin_demo/      # Plugin package (NO conflict with yoker!)
    __init__.py           # Plugin manifest with __YOKER_MANIFEST__
    tools.py              # echo tool implementation + plugin config
    hooks.py              # pipeline hook implementations + factories
    agents/
      demo.md             # Demo agent definition
    skills/
      greeting/
        SKILL.md          # Greeting skill definition
```

## Usage

### Installation

```bash
# From yoker root directory
cd /path/to/yoker
uv pip install -e examples/plugins/demo

# Or from plugin directory
cd examples/plugins/demo
uv pip install -e .
```

### Verification

```bash
# Verify installation
python -c "import yoker_plugin_demo; print(yoker_plugin_demo.__YOKER_MANIFEST__)"
# Output: PluginManifest(tools=[<function echo at 0x...>], skills_dir='skills', agents_dir='agents')
```

### Running with Plugin

```bash
# Run yoker with demo plugin
# (requires [plugins] enabled = true and [plugins.trusted] yoker_plugin_demo = true)
uv run yoker --with yoker_plugin_demo --agent-name demo

# The agent can now use:
# - echo tool (namespaced as "yoker_plugin_demo:echo" when loaded via plugin)
# - greeting skill (via /greeting)
# - demo agent definition
```

### Programmatic Loading

Plugin components are discovered via the `load_plugins(config, extra_plugins=())`
generator (in `yoker.plugins`) and registered through the `register_plugin_*`
methods on each registry. `load_plugins` applies the global-enabled gate and
per-plugin security checks, then yields `PluginComponents` (tools, skills,
agents, source) for the registries to consume.

```python
from yoker.config import Config
from yoker.plugins import load_plugins
from yoker.tools import ToolRegistry
from yoker.skills import SkillRegistry

config = Config()
config.plugins.enabled = True

# Load the plugin (plus the always-loaded yoker builtin) and register
# tools and skills. load_plugins yields PluginComponents — registries
# apply namespacing via the register_plugin_* methods.
plugins = list(load_plugins(config, extra_plugins=("yoker_plugin_demo",)))

tool_registry = ToolRegistry()
tool_registry.register_plugin_tools(plugins, config)

skill_registry = SkillRegistry()
skill_registry.register_plugin_skills(plugins)

# Plugin agents are registered on the AgentRegistry via
# register_configured_plugin_agents (used by Session); the PluginComponents
# yielded above carry the loaded agent definitions in `.agents`.
```

For direct single-package discovery, use `load_plugin(package_name)` to get a
`PluginComponents` without the enabled/security gating, then register it
manually with the registry `register_plugin_*` methods (or `register_all` with
an explicit namespace).

## Testing

The demo plugin is exercised through Yoker's main test suite, which validates:

- Plugin discovery and import
- Manifest declaration
- Tool functionality
- Skill loading
- Agent loading
- Registration with namespaces

Run the relevant tests from the project root:

```bash
pytest tests/test_plugins/test_loader.py -v
```

## Plugin Development Notes

### Package Naming

**CRITICAL**: The package directory MUST NOT conflict with the main `yoker` package. Use a unique name like `yoker_plugin_demo` instead of `yoker`.

### Manifest

The plugin exports `__YOKER_MANIFEST__` in `yoker_plugin_demo/__init__.py`:

```python
__YOKER_MANIFEST__ = PluginManifest(
  tools=[echo],
  skills_dir="skills",
  agents_dir="agents",
)
```

### Tools

Tools are plain functions or callable class instances:
1. Annotate string parameters with `yoker.tools.annotations` markers (`ReadPath`, `WritePath`, `Url`, `Query`, `Text`).
2. Use the function/class docstring as the tool description, or set `__yoker_description__`.
3. Return any JSON-serializable value; the harness wraps results and exceptions in `ToolResult`.

### Skills

Skills are Markdown files with YAML frontmatter:

```markdown
---
name: greeting
description: A friendly greeting skill
triggers:
  - hello
  - hi
---

## Instructions
... skill content ...
```

### Agents

Agents are Markdown files with YAML frontmatter:

```markdown
---
name: demo
description: A demonstration agent
model: llama3.2:latest
tools:
  - demo:echo
---

System prompt content...
```

## Why the Package Rename?

The original structure had `yoker/` subdirectory which conflicts with the main yoker package when installed. The new structure uses `yoker_plugin_demo/` to:

1. Avoid namespace collision with yoker package
2. Allow both packages to be installed simultaneously
3. Follow Python package naming best practices
4. Make the plugin import path explicit (`import yoker_plugin_demo`)

## Current Limitations

1. Skills must be at the package level (`yoker_plugin_demo/skills/`)
2. Agent files must end with `.md` extension
3. Skill files must be named `SKILL.md`
