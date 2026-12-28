# Ecosystem

The yoker program spans several packages — each a separate repository,
versioned and documented independently. This page is the map and the
**dispatch table to each project's own documentation site** (per DEC-19,
every project maintains its own Read-the-Docs site next to its code).

## Core

| Package | Role | Code | Docs |
|---|---|---|---|
| `yoker-core` | The SDK / agent harness — the development home | [GitHub](https://github.com/christophevg/yoker-core) · [PyPI: yoker-core](https://pypi.org/project/yoker-core/) | [yoker-core.readthedocs.io](https://yoker-core.readthedocs.io/) |

## Program

| Package | Role | Code | Docs |
|---|---|---|---|
| `yoker` | Top-level entry package + console-script dispatcher + program management | [GitHub](https://github.com/christophevg/yoker) · [PyPI: yoker](https://pypi.org/project/yoker/) | *this site* |

## Satellites

Installed alongside the SDK; each **installs its own commands** into the
`yoker` dispatcher (see [Command Dispatching](dispatch.md)).

| Package | Namespace | Role | Code | Docs |
|---|---|---|---|---|
| `yoker-cli` | `cli`, `init` | Interactive chat + CLI apps | [GitHub](https://github.com/christophevg/yoker-cli) · [PyPI: yoker-cli](https://pypi.org/project/yoker-cli/) | [yoker-cli.readthedocs.io](https://yoker-cli.readthedocs.io/) |
| `yoker-test` | `test` | Agentic-project evaluation framework — **in development, no docs yet** | [GitHub](https://github.com/christophevg/yoker-test) | — |
| `yoker-memory` | `memory` | Agent memory — **in development, no docs yet** | [GitHub](https://github.com/christophevg/yoker-memory) | — |

## Utility commands (shipped with the SDK)

| Package | Namespaces | Role | Code | Docs |
|---|---|---|---|---|
| `yoker-core` | `inspect`, `config`, `container` | Read-only source report · effective-config display · container scaffolding | [yoker-core on GitHub](https://github.com/christophevg/yoker-core) | [yoker-core.readthedocs.io](https://yoker-core.readthedocs.io/) |

## Paused

| Package | Status |
|---|---|
| `yoker-chat` | Roomz bridge, development paused (branch `feature/136-dependency-upgrade`); scope will move to a future `yoker-bridge` (see [Ideas in incubation](#ideas-in-incubation)) |

## Plugins & demo packages

Standalone packages that call into yoker as an SDK (not installed as
commands).

| Package | Role | Code |
|---|---|---|
| `yoker-assistant` | Email personal assistant — yoker-as-SDK showcase | [GitHub](https://github.com/christophevg/yoker-assistant) · [yoker-assistant.readthedocs.io](https://yoker-assistant.readthedocs.io/) |
| `yoker-writing-assistant` | Writing-assistance plugin — yoker-as-runtime showcase | [GitHub](https://github.com/christophevg/yoker-writing-assistant) |
| `yoker-examples` | Didactic example packages, read-and-run | [GitHub](https://github.com/christophevg/yoker-examples) |
| `yoker-plugin-demo` | Reference plugin skeleton (rides yoker-examples) | [GitHub](https://github.com/christophevg/yoker-plugin-demo) |

## Ideas in incubation

Scoping only — boundaries undefined (see the [decision log](https://github.com/christophevg/yoker/blob/master/DECISIONS.md)).

| Package | Idea |
|---|---|
| `yoker-bridge` | Chat-room bridge (successor of yoker-chat's roomz role) |
| `yoker-dashboard` | Displays streaming agent output |
| `yoker-macos` | Quick one-off chats from the Mac |
| `yoker-cloud` | yoker-as-a-service, spin up instances |
| `yoker-ios` | Manage instances from iPhone |
