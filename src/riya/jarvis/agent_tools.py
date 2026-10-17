"""Tools that only make sense for the assistant itself: time, voice, memory."""

from __future__ import annotations

from riya.tools.builtin.helpers import i, make_tool, props, s

from .scheduler import Scheduler


def create_schedule_tools(scheduler: Scheduler) -> list:
    def add(goal: str, in_minutes: float | None = None, at: str | None = None,
            every_minutes: float | None = None, daily_at: str | None = None) -> dict:
        task = scheduler.add(
            goal,
            in_seconds=in_minutes * 60 if in_minutes is not None else None,
            at=at,
            every_seconds=every_minutes * 60 if every_minutes is not None else None,
            daily_at=daily_at,
        )

        return {"id": task.id, "scheduled": task.describe()}

    def list_tasks() -> list:
        return [task.describe() for task in scheduler.list()]

    def cancel(id: str) -> dict:
        return {"cancelled": scheduler.cancel(id)}

    return [
        make_tool(
            "schedule.add",
            "Do something later. The goal is given back to you when it is due, "
            "so word it as an instruction, e.g. 'Tell the user to stretch'. "
            "Give exactly one of in_minutes, at (HH:MM today/tomorrow), "
            "every_minutes (min 1) or daily_at (HH:MM).",
            add,
            props(["goal"], goal=s("What to do when it is due."),
                  in_minutes={"type": "number", "description": "Minutes from now."},
                  at=s("Local time HH:MM."),
                  every_minutes={"type": "number", "description": "Repeat interval in minutes."},
                  daily_at=s("Local time HH:MM, every day.")),
            category="schedule",
        ),
        make_tool("schedule.list", "List scheduled tasks and reminders.", list_tasks,
                  risk="safe", category="schedule"),
        make_tool("schedule.cancel", "Cancel a scheduled task by id.", cancel,
                  props(["id"], id=s("Task id from schedule.list.")), category="schedule"),
    ]


def create_voice_tools(deliver) -> list:
    def say(text: str) -> dict:
        deliver(text)

        return {"said": text}

    return [
        make_tool(
            "voice.say",
            "Say something to the user out loud and on screen. Use this to deliver "
            "reminders and scheduled results; your final reply is already shown "
            "or spoken, so do not use it for that.",
            say, props(["text"], text=s("What to say.")),
            category="voice",
        )
    ]


def create_memory_tools(memory) -> list:
    def remember(fact: str, importance: int = 1) -> dict:
        memory.remember(fact, importance=importance)

        return {"remembered": fact}

    def recall(query: str) -> list:
        return memory.recall(query, limit=5)

    return [
        make_tool(
            "memory.remember",
            "Save a lasting fact or preference about the user to long-term memory.",
            remember,
            props(["fact"], fact=s("The fact, as a full sentence."),
                  importance=i("1 (minor) to 5 (important).")),
            category="memory",
        ),
        make_tool("memory.recall", "Search long-term memory.", recall,
                  props(["query"], query=s("What to look for.")),
                  risk="safe", category="memory"),
    ]
