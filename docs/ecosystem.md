# Ecosystem

The yoker program spans several packages — each a separate repository,
versioned and documented independently. This page is the map and the
**dispatch table to each project's own documentation site** (per DEC-19,
every project maintains its own Read-the-Docs site next to its code).

## Core

| Package | Role | Code | Docs |
|---|---|---|---|
| `yoker-core` | The SDK / agent harness — the development home | [GitHub](https://github.com/christophevg/yoker-core) · [PyPI](https://pypi.org/project/yoker/) | [yoker-core.readthedocs.io](https://yoker-core.readthedocs.io/) |

## Program

| Package | Role | Code | Docs |
|---|---|---|---|
| `yoker` | Top-level entry package + console-script dispatcher + program management | [GitHub](https://github.com/christophevg/yoker) · [PyPI](https://pypi.org/project/yoker/) | *this site* |

## Satellites

Installed alongside the SDK; each **installs its own commands** into the
`yoker` dispatcher (see [Command Dispatching](dispatch.md)).

| Package | Namespace | Role | Code | Docs |
|---|---|---|---|---|
| `yoker-cli` | `cli` | Interactive chat + CLI apps | [GitHub](https://github.com/christophevg/yoker-cli) | [yoker-cli.readthedocs.io](https://yoker-cli.readthedocs.io/) |
| `yoker-test` | `test` | Agentic-project evaluation framework | [GitHub](https://github.com/christophevg/yoker-test) | [yoker-test.readthedocs.io](https://yoker-test.readthedocs.io/) |
| `yoker-memory` | `memory` | Agent memory | [GitHub](https://github.com/christophevg/yoker-memory) | [yoker-memory.readthedocs.io](https://yoker-memory.readthedocs.io/) |

## Plugins & demo packages

Standalone packages that call into yoker as an SDK (not installed as
commands).

| Package | Role | Code |
|---|---|---|
| `yoker-assistant` | Agent-assistance plugin (demo/reference) | [GitHub](https://github.com/christophevg/yoker-assistant) |
| `yoker-writing-assistant` | Writing-assistance plugin (demo/reference) | [GitHub](https://github.com/christophevg/yoker-writing-assistant) |

## Ideas in incubation

Scoping only — boundaries undefined (see the [decision log](https://github.com/christophevg/yoker/blob/master/DECISIONS.md)).

| Package | Idea |
|---|---|
| `yoker-bridge` | Chat-room bridge (successor of yoker-chat's roomz role) |
| `yoker-dashboard` | Displays streaming agent output |
| `yoker-macos` | Quick one-off chats from the Mac |
| `yoker-cloud` | yoker-as-a-service, spin up instances |
| `yoker-ios` | Manage instances from iPhone |
