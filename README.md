# yoker

**A Python-first agent harness framework with configurable tools and
guardrails — one who yokes agents together.**

This repository is the home of the **top-level `yoker` package** and of the
**yoker program management**.

## What this package is

As of 0.14.0, the `yoker` distribution is an **aggregating name-pass-through
package**: it carries **no source code of its own**. Installing it installs
the actual SDK from its sibling distribution:

```bash
pip install yoker        # → installs yoker-core ~= 0.14.0
uvx yoker                #    ...unchanged behavior for users
```

The framework itself lives in **[yoker-core](https://github.com/christophevg/yoker-core)**
(a fork carrying the full pre-0.14.0 history) and develops there. The import
package stays `yoker`; the console script stays `yoker`. For consumers nothing
changes; for the ecosystem this is the seam that lets the SDK, plugins, and
applications (satellite packages) evolve in independent repositories and
release cycles.

Versioning: the aggregator follows yoker-core's minor releases in lock-step
(`~=X.Y.0` pin), while core patch releases flow to users without an
aggregator release. Satellite packages are versioned independently.

## Ecosystem

| Package | Role |
|---|---|
| `yoker-core` | The SDK/agent harness (this ecosystem's development home) |
| `yoker` | This package — top-level name + aggregator + program management |
| `yoker-chat`, `yoker-test`, `yoker-assistant`, `yoker-writing-assistant`, `yoker-memory` | Satellites (plugin projects) |

## Program management

This repository also serves as the program level's home: the normative
`STANDARDS.md`, the ecosystem map (`ECOSYSTEM.md`) and the decision log
(`DECISIONS.md`) are tracked here; each satellite project and the SDK carry
verbatim `STANDARDS.md` copies audited from here.

## License

MIT — see [LICENSE](LICENSE).
