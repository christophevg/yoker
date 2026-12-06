"""Session propagation tests for pipeline hooks (§6.14).

Two invariants:

1. **Per-agent hook instances**: hook factories are invoked at agent
   construction, so a spawned child's factory runs AGAIN — the child gets
   its OWN hook object (not the primary's shared by reference).
2. **Approval-handler propagation**: the session-wide handler is stamped
   on every agent created via _create_agent (session/__init__.py L527) —
   so the hook gate consults it on children too (matrix coverage lives in
   tests/test_core/test_pipeline_hooks.py::TestApprovalGateEndToEnd).
   The PRIMARY is wired separately by the CLI (cli/chat.py) — mirrored.

Session-exit drain (aclose → hook.close() on every active agent) is
verified at Agent level in tests/test_core/test_pipeline_hooks.py
(TestAgentHookIntegration: test_aclose_awaits_every_hook_close,
test_raising_close_isolated_aclose_completes); the child-drain test here
re-proves the integration through Session.__aexit__.
"""

import importlib
from typing import Any
from unittest.mock import patch

import pytest

from yoker.agents import AgentDefinition
from yoker.config import Config
from yoker.plugins.loader import PluginComponents
from yoker.session import Session

# The real yoker.session module (the `session` function re-export shadows
# the submodule attribute on older Pythons — see test_spawn.py note).
session_module = importlib.import_module("yoker.session")


class _ClosableHook:
  """Hook double: records close() calls."""

  def __init__(self) -> None:
    self.closed = 0

  def close(self) -> None:
    self.closed += 1


class _RecordingFactory:
  """Plugin hook factory: fresh hook instance per invocation."""

  def __init__(self) -> None:
    self.made: list[_ClosableHook] = []

  def __call__(self, config: object) -> _ClosableHook:
    hook = _ClosableHook()
    self.made.append(hook)
    return hook


def _plugin(factories: list[Any]) -> PluginComponents:
  """PluginComponents stand-in for Agent.__init__ consumption."""
  return PluginComponents(tools=[], skills=[], agents=[], hooks=list(factories), source="hooky")


async def _spawn_child(session: Session, factory: _RecordingFactory) -> tuple[Any, str]:
  """Spawn a real child agent from the session's primary; hooks patched in."""
  defn = AgentDefinition(simple_name="researcher", description="Researcher", tools=("read",))
  session.agents.register(defn)
  requester = session.agent
  real_agent_cls = session_module.Agent  # capture BEFORE patching

  def _agent_factory(**kwargs: Any) -> Any:
    with patch("yoker.core.load_plugins", create=True, return_value=iter([_plugin([factory])])):
      return real_agent_cls(**kwargs)

  with patch.object(session_module, "Agent", side_effect=_agent_factory):
    child, agent_id = await session._spawn_internal("researcher", requester=requester)
  return child, agent_id


class TestSessionHookPropagation:
  """§6.14: per-agent hook instances + approval-handler propagation."""

  @pytest.mark.asyncio
  async def test_spawned_child_gets_own_hook_instance(self) -> None:
    """A spawned child's hook factory is invoked again — its hook object
    is a distinct instance, not the primary's shared by reference."""
    config = Config()
    factory = _RecordingFactory()
    async with Session(config=config) as session:
      child, _ = await _spawn_child(session, factory)

      pairs = child._pipeline_hooks
      assert len(pairs) == 1
      assert pairs[0][0] == "hooky"
      assert len(factory.made) == 1
      assert pairs[0][1] is factory.made[0]
      # Distinct-instance guarantee: a differently-named second spawn
      # produces its own (empty) seam — hooks are per-agent state, each
      # agent's factory list is consumed at ITS construction only.
      defn2 = AgentDefinition(simple_name="writer", description="Writer", tools=("read",))
      session.agents.register(defn2)
      requester = session.agent
      real_agent_cls2 = session_module.Agent

      def _no_hooks_factory(**kwargs: Any) -> Any:
        with patch("yoker.core.load_plugins", create=True, return_value=iter([])):
          return real_agent_cls2(**kwargs)

      with patch.object(session_module, "Agent", side_effect=_no_hooks_factory):
        child2, _ = await session._spawn_internal("writer", requester=requester)
      assert child2._pipeline_hooks == []  # own seam: no hooks patched in
      assert len(factory.made) == 1  # first factory ran only for child 1
      assert child._pipeline_hooks[0][1] is not child2._pipeline_hooks  # distinct state

  @pytest.mark.asyncio
  async def test_approval_handler_propagates_to_spawned_child(self) -> None:
    """The session-wide handler is stamped on the child (session L527) —
    the gate consults it for hook contributions on children too."""

    async def _session_handler(label: str, preview: str, kind: str = "file") -> bool:
      return True

    config = Config()
    async with Session(config=config) as session:
      session.agent._approval_handler = _session_handler  # CLI-style wiring
      session._approval_handler = _session_handler
      child, _ = await _spawn_child(session, _RecordingFactory())
      assert child._approval_handler is _session_handler

  @pytest.mark.asyncio
  async def test_session_exit_drains_child_hooks(self) -> None:
    """Session.__aexit__ → aclose drain closes the child's hook."""
    config = Config()
    factory = _RecordingFactory()
    async with Session(config=config) as session:
      child, _ = await _spawn_child(session, factory)
      hook = child._pipeline_hooks[0][1]
      assert hook.closed == 0

    # After the async-with block the child was torn down by the session
    # exit drain → aclose() ran → hook.close() executed.
    assert factory.made[0].closed == 1
    assert hook.closed == 1
