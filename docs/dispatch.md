# Command Dispatching

`yoker <command>` is a thin **dispatching** front-end. The top-level `yoker`
package owns only the entry surface — version/help builtins and routing of a
command namespace to the package that provides it. Any functionality beyond
those builtins lives in satellite packages, and **installation *is*
registration**.

## The model

1. You type `yoker cli chat ...` (for example).
2. The dispatcher resolves the first token (`cli`) against the
   [`yoker.commands`](https://packaging.python.org/en/latest/specifications/entry-points/)
   entry-point group.
3. The namespace token is **popped** and the provider module's `main()` is
   called — it reads `sys.argv` as if its own script had been invoked.

Deep help is the satellite's, not the umbrella's: `yoker cli --help` is
answered by the provider. The umbrella's top-level help lists builtins plus
one line per installed namespace: when the provider registers a summary in
the optional [`yoker.commands_summaries`]
(https://packaging.python.org/en/latest/specifications/entry-points/)
group, that per-namespace line is used (the summary target must be a plain
string constant in a TOP-LEVEL module — sibling of the package, e.g.
`_yoker_cli_meta.py` — whose import from site-packages bypasses the
provider's package `__init__` entirely, keeping help framework-free);
otherwise the line falls back to the package's metadata Summary.

## Registering a command namespace

A satellite (or any package) registers by declaring an entry point in its
`pyproject.toml`. The entry point's **name** is the namespace the user
types; the **value** is the entry point target whose `main()` is called:

```toml
# satellite pyproject.toml — installation IS registration
[project.entry-points."yoker.commands"]
# no colon → the entry point IS the module carrying main();
# with a colon → the attribute's main() is called.
cli = "yoker_cli.__main__"      # multi-command satellite
init = "yoker_cli.init"         # single-command namespace

# optional: per-namespace help descriptions (top-level `yoker help`);
# values are plain string constants in a TOP-LEVEL constants module
# (sibling of the package in src/; shipped via the wheel — see
# yoker-core/yoker-cli pyprojects). A top-level module's import never
# executes the package `__init__`, so `yoker help` stays instant.
[project.entry-points."yoker.commands_summaries"]
cli = "_yoker_cli_meta:CLI_SUMMARY"
init = "_yoker_cli_meta:INIT_SUMMARY"
```

The `main()` contract (DEC-22, prototype-validated):

```python
def main() -> None:
    # reads sys.argv itself, as if its own script had been called
```

## Built-in commands

| Command | Behavior |
|---|---|
| `yoker version` | Print the installed `yoker` distribution version |
| `yoker help` (or bare `yoker` / `-h` / `--help`) | Builtins + one line per installed namespace |

## Command namespaces

| Namespace | Package | Install | Documentation |
|---|---|---|---|
| `cli` | [yoker-cli](https://github.com/christophevg/yoker-cli) | `pip install yoker-cli` | [yoker-cli docs](https://yoker-cli.readthedocs.io/) |
| `init` | [yoker-cli](https://github.com/christophevg/yoker-cli) | `pip install yoker-cli` | [yoker-cli docs](https://yoker-cli.readthedocs.io/) |
| `inspect`, `config`, `container` | [yoker-core](https://github.com/christophevg/yoker-core) | `pip install yoker-core` | [yoker-core docs](https://yoker-core.readthedocs.io/) |

Core's namespaces ship with the SDK itself; where the interactive commands
(yoker-cli) and these utility commands are documented is covered in
[yoker-cli's command reference](
https://yoker-cli.readthedocs.io/en/latest/cli/#the-namespace-layout).

## Unknown namespaces

Typing a namespace that is not installed produces the top-level help plus an
install hint — when the namespace is known to the umbrella's static provider
map. Entry points can only enumerate what *is* installed, so absence is
mirrored in a tiny static hint map inside the dispatcher (`cli` and `init`
→ `yoker-cli`).

## Notes

- The dispatcher lives in the `yoker_dispatch` import package — deliberately
  **not** in the `yoker` import package, so the umbrella's files never
  overlap yoker-core's installed tree.
- See the [decision log](https://github.com/christophevg/yoker/blob/master/DECISIONS.md)
  (DEC-09, DEC-21, DEC-22) for the design history.
