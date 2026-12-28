"""Tests for the umbrella's pop-and-delegate command dispatcher (DEC-22).

Dispatch is validated by injecting fake EntryPoints through the module's
``entry_points`` symbol — the code under test is the REAL dispatch
logic (token routing, pop, provider selection, help rendering). Stdlib
entry-point discovery itself is stdlib's responsibility and is
exercised for real in the wave's e2e step (co-installed yoker-cli).

The fake provider asserts the DEC-22 pop contract from the provider
side: post-pop, ``sys.argv`` is the command token + options (as if the
satellite's own script had been invoked) and the namespace token is
GONE.
"""

from __future__ import annotations

import sys
from importlib.metadata import EntryPoint
from types import SimpleNamespace
from typing import Any

import pytest

import yoker_dispatch.__main__ as dispatcher
from yoker_dispatch.__main__ import cmd_version, dispatch


def fake_ep(name: str, main: Any) -> Any:
  """A stdlib-shaped EntryPoint with a dist carrying a known Summary."""
  return SimpleNamespace(
    name=name,
    load=lambda: SimpleNamespace(main=main),
    dist=SimpleNamespace(
      name="yoker-cli",
      metadata={"Summary": "The interactive chat CLI for yoker"},
    ),
  )


@pytest.fixture
def fake_provider(monkeypatch: pytest.MonkeyPatch) -> dict[str, list[str]]:
  """Dispatch against one fake installed provider: namespace `cli`.

  The fake main() records post-pop ``sys.argv`` — the provider-side
  view of the DEC-22 pop contract.
  """
  calls: dict[str, list[str]] = {"argv": []}

  def fake_main() -> None:
    calls["argv"] = list(sys.argv)
    print("fake-provider-ran")

  monkeypatch.setattr(
    dispatcher,
    "entry_points",
    lambda group: (
      [fake_ep("cli", fake_main)]
      if group == "yoker.commands"
      else []  # the summaries group is intentionally empty here
    ),
  )
  return calls


def test_version_builtin(capsys: pytest.CaptureFixture[str]) -> None:
  """`yoker version` prints the umbrella dist version."""
  cmd_version()
  out = capsys.readouterr().out.strip()
  assert out[0].isdigit()  # looks like a version
  assert out != "unknown"


def test_help_lists_builtins(
  monkeypatch: pytest.MonkeyPatch,
  capsys: pytest.CaptureFixture[str],
) -> None:
  """Help shows the two builtins plus absent KNOWN-provider hints.

  With no entry points installed, the `cli` hint line still lists
  (that's the KNOWN_PROVIDERS map at work — the wart, deliberately).
  """
  monkeypatch.setattr(dispatcher, "entry_points", lambda group: [])
  sys.argv = ["yoker", "help"]
  dispatch()
  out = capsys.readouterr().out
  assert "version" in out
  assert "help" in out
  assert "pip install yoker-cli" in out  # the known-absent hint section


def test_help_lists_installed_namespace(
  fake_provider: dict[str, list[str]],
  capsys: pytest.CaptureFixture[str],
) -> None:
  """Help (bare dispatch) lists installed namespaces from metadata."""
  sys.argv = ["yoker", "help"]
  dispatch()
  out = capsys.readouterr().out
  assert "cli" in out
  assert "The interactive chat CLI for yoker" in out


def test_help_prefers_registered_summary(
  monkeypatch: pytest.MonkeyPatch,
  capsys: pytest.CaptureFixture[str],
) -> None:
  """A registered summary constant is preferred over the dist Summary."""
  monkeypatch.setattr(
    dispatcher,
    "entry_points",
    lambda group: (
      [fake_ep("cli", lambda: None)]
      if group == "yoker.commands"
      else [
        SimpleNamespace(
          name="cli",
          load=lambda: (
            "Interact with your LLM from the command line: chat, run or loop."
          ),
          dist=SimpleNamespace(
            name="yoker-cli",
            metadata={"Summary": "DIST-LEVEL-SENTINEL"},
          ),
        )
      ]
    ),
  )
  sys.argv = ["yoker", "help"]
  dispatch()
  out = capsys.readouterr().out
  assert "Interact with your LLM from the command line" in out
  assert "DIST-LEVEL-SENTINEL" not in out


def test_non_str_summary_falls_back_to_dist_summary(
  monkeypatch: pytest.MonkeyPatch,
  capsys: pytest.CaptureFixture[str],
) -> None:
  """A summary EP drifting off-contract degrades to the dist Summary.

  A summary target must be a plain string (``module:CONSTANT``); if it
  produces anything else, help renders the dist Summary instead of a
  Python repr.
  """
  monkeypatch.setattr(
    dispatcher,
    "entry_points",
    lambda group: (
      [fake_ep("cli", lambda: None)]
      if group == "yoker.commands"
      else [
        SimpleNamespace(
          name="cli",
          load=lambda: SimpleNamespace(main=lambda: None),  # non-str drift
          dist=SimpleNamespace(
            name="yoker-cli",
            metadata={"Summary": "The interactive chat CLI for yoker"},
          ),
        )
      ]
    ),
  )
  sys.argv = ["yoker", "help"]
  dispatch()
  out = capsys.readouterr().out
  assert "The interactive chat CLI for yoker" in out
  assert "namespace(main=" not in out


def test_pop_and_delegate_contract(
  fake_provider: dict[str, list[str]],
  capsys: pytest.CaptureFixture[str],
) -> None:
  """Dispatch pops the namespace; provider sees argv as its own script.

  Post-pop contract (prototype test.py): provider main() reads
  sys.argv == command token + options, namespace token GONE, program
  name (argv[0]) unchanged (cosmetic wart, accepted).
  """
  sys.argv = ["yoker", "cli", "chat", "--model", "X"]
  dispatch()
  assert fake_provider["argv"] == ["yoker", "chat", "--model", "X"]
  assert "fake-provider-ran" in capsys.readouterr().out


def test_provider_module_without_main(monkeypatch: pytest.MonkeyPatch) -> None:
  """A provider module lacking main() is a loud satellite-contract error."""
  monkeypatch.setattr(
    dispatcher,
    "entry_points",
    lambda group: (
      [
        SimpleNamespace(
          name="cli",
          load=lambda: SimpleNamespace(),  # module shape without main()
          dist=None,
        )
      ]
      if group == "yoker.commands"
      else []  # summaries group empty — irrelevant to this contract
    ),
  )
  sys.argv = ["yoker", "cli"]
  with pytest.raises(AttributeError):
    dispatch()


def test_bare_yoker_shows_help(
  monkeypatch: pytest.MonkeyPatch,
  capsys: pytest.CaptureFixture[str],
) -> None:
  """Bare invocation shows help (DEC-21's bare-chat shortcut is gone)."""
  monkeypatch.setattr(dispatcher, "entry_points", lambda group: [])
  sys.argv = ["yoker"]
  dispatch()
  out = capsys.readouterr().out
  assert "usage" in out
  assert "help" in out


def test_unknown_command_fails_loudly(
  monkeypatch: pytest.MonkeyPatch,
  capsys: pytest.CaptureFixture[str],
) -> None:
  """Unknown first token (unknown to hints too): message + exit 2."""
  monkeypatch.setattr(dispatcher, "entry_points", lambda group: [])
  sys.argv = ["yoker", "frobnicate"]
  with pytest.raises(SystemExit) as exc:
    dispatch()
  assert exc.value.code == 2
  err = capsys.readouterr().err
  assert "unknown command" in err


def test_known_absent_provider_gets_install_hint(
  monkeypatch: pytest.MonkeyPatch,
  capsys: pytest.CaptureFixture[str],
) -> None:
  """A known-but-absent namespace (`cli` without yoker-cli) gets a hint."""
  monkeypatch.setattr(dispatcher, "entry_points", lambda group: [])
  sys.argv = ["yoker", "cli"]
  with pytest.raises(SystemExit) as exc:
    dispatch()
  assert exc.value.code == 2
  err = capsys.readouterr().err
  assert "yoker-cli" in err
  assert "pip install" in err


def _unused_guard() -> None:  # pragma: no cover — keeps EntryPoint import honest
  """EntryPoint is the stdlib type the fakes must stay shape-compatible with."""
  _ = EntryPoint(name="x", value="x", group="yoker.commands")
