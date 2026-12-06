"""Event system for Yoker agents."""

from yoker.events.recorder import EventRecorder, deserialize_event, serialize_event
from yoker.events.session_event import SessionEvent
from yoker.events.types import (
  AgentFinishedEvent,
  AgentMessageEvent,
  AgentSpawnedEvent,
  CommandEvent,
  ContentChunkEvent,
  ContentEndEvent,
  ContentStartEvent,
  ContextOverflowEvent,
  Event,
  EventCallback,
  EventType,
  HookAppliedEvent,
  SessionEndEvent,
  SessionStartEvent,
  ThinkingChunkEvent,
  ThinkingEndEvent,
  ThinkingStartEvent,
  TimeoutEvent,
  ToolCallEvent,
  ToolContentEvent,
  ToolResultEvent,
  TurnAbortedEvent,
  TurnEndEvent,
  TurnStartEvent,
)

__all__ = [
  # Base
  "Event",
  "EventType",
  "EventCallback",
  # Turn
  "TurnStartEvent",
  "TurnEndEvent",
  "TurnAbortedEvent",
  # Thinking
  "ThinkingStartEvent",
  "ThinkingChunkEvent",
  "ThinkingEndEvent",
  # Content
  "ContentStartEvent",
  "ContentChunkEvent",
  "ContentEndEvent",
  # Tool
  "ToolCallEvent",
  "ToolContentEvent",
  "ToolResultEvent",
  # Command
  "CommandEvent",
  # Session lifecycle
  "SessionStartEvent",
  "SessionEndEvent",
  "AgentSpawnedEvent",
  "AgentFinishedEvent",
  "AgentMessageEvent",
  # Agent health
  "TimeoutEvent",
  # Context management
  "ContextOverflowEvent",
  # Pipeline hooks
  "HookAppliedEvent",
  # Session event envelope
  "SessionEvent",
  # Recording and Replay
  "EventRecorder",
  "serialize_event",
  "deserialize_event",
]
