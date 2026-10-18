"""Puts the pieces together: settings -> tools -> brain -> agent."""

from __future__ import annotations

import sys
import weakref

from riya.ai.tool_service import ToolService
from riya.tools.api import ToolAPI
from riya.tools.builtin import (
    create_application_tools,
    create_filesystem_tools,
    create_process_tools,
    create_system_info_tools,
)
from riya.tools.builtin.browser import BrowserSession, create_browser_tools
from riya.tools.builtin.camera import create_camera_tools
from riya.tools.builtin.desktop import create_desktop_tools
from riya.tools.builtin.devices import create_device_tools
from riya.tools.builtin.docs import create_doc_tools
from riya.tools.builtin.files import create_file_tools
from riya.tools.builtin.hardware import create_hardware_tools
from riya.tools.builtin.helpers import schema_from_handler
from riya.tools.builtin.ocr import create_ocr_tools
from riya.tools.builtin.office import create_office_tools
from riya.tools.builtin.web import create_web_tools
from riya.tools.registry import ToolRegistry
from riya.tools.safety import SafetyPolicy

from .agent import Agent
from .agent_tools import (
    create_memory_tools,
    create_schedule_tools,
    create_voice_tools,
    create_watch_tools,
)
from .selfcontrol import create_ai_tools
from .triggers import Context, WatcherRunner, WatcherStore
from .audit import AuditLog
from .brain import build_stack
from .scheduler import Scheduler, SchedulerRunner
from .settings import load_settings
from .voice import Speaker

PROACTIVE_ID = "proactive"
PROACTIVE_GOAL = (
    "Quietly review this machine (battery, disk, memory, anything that looks "
    "wrong) and my scheduled tasks. If there is something I should know about "
    "right now, tell me in one sentence. Otherwise reply with exactly: NOTHING"
)

# Legacy tools worth giving the agent. process.kill is deliberately absent:
# the agent closes applications by name through app.close instead.
_LEGACY_SKIP = {"process.kill", "system.architecture", "system.python",
                "system.hostname", "system.user", "app.launch"}


def build_tools(settings, scheduler, speaker, deliver, memory=None, *, browser=None, watchers=None,
                jarvis=None, ha=None) -> ToolService:
    registry = ToolRegistry()
    tools = []

    for factory in (
        create_filesystem_tools,
        create_process_tools,
        create_system_info_tools,
        create_application_tools,
    ):
        for tool in factory():
            if tool.name in _LEGACY_SKIP:
                continue

            # Most legacy tools shipped with no schema; derive one so the
            # model knows the argument names.
            if not tool.input_schema:
                tool.input_schema = schema_from_handler(tool.handler)

            tools.append(tool)

    tools += create_desktop_tools()
    tools += create_ocr_tools()
    tools += create_web_tools()
    tools += create_hardware_tools()
    tools += create_device_tools()
    tools += create_camera_tools()
    tools += create_file_tools()
    tools += create_doc_tools()
    tools += create_office_tools(lambda: jarvis.settings if jarvis is not None else settings)

    if browser is not None:
        from riya.tools.builtin.youtube import create_video_tools as video_tools

        tools += create_browser_tools(browser)
        tools += video_tools(browser)

    if watchers is not None:
        tools += create_watch_tools(watchers)

    if jarvis is not None:
        tools += create_ai_tools(jarvis)
    tools += create_schedule_tools(scheduler)
    tools += create_voice_tools(deliver)

    if memory is not None:
        tools += create_memory_tools(memory)

    if ha is not None:
        from riya.tools.builtin.home import create_home_tools

        tools += create_home_tools(ha)

    for tool in tools:
        registry.register(tool, replace=True)

    api = ToolAPI(registry=registry, safety=SafetyPolicy(), timeout=180)

    return ToolService(api=api)


def install_embedder(model, settings=None) -> bool:
    """Upgrade memory search from word overlap to a local embedding model."""

    from riya.memory import embeddings

    from .transports import transport_for

    transport = transport_for(model, settings)
    cache: dict[str, list[float]] = {}

    def embed(text: str):
        if text not in cache:
            try:
                cache[text] = transport.embed(model, [text])[0]
            except Exception:
                # The embedding server went away: fall back for good rather
                # than mixing two kinds of vectors.
                embeddings.set_embedder(None)

                return embeddings.default_embed(text)

        return cache[text]

    # Probe the model itself: embed() hides failures behind its fallback.
    try:
        transport.embed(model, ["test"])
    except Exception:
        return False

    if embeddings.get_embedder() is embeddings.default_embed:
        embeddings.set_embedder(embed)

        return True

    return False


class Jarvis:
    """Everything one running assistant needs."""

    def __init__(
        self,
        settings=None,
        *,
        stack=None,
        brain=None,
        speaker=None,
        scheduler=None,
        memory=None,
        audit=None,
        out=None,
    ):
        self.settings = settings or load_settings()
        self.vision = None

        if brain is None:
            stack = stack or build_stack(self.settings)
            brain, self.fast, self.vision = stack.brain, stack.fast, stack.vision

            if stack.embed is not None:
                install_embedder(stack.embed, self.settings)
        else:
            self.fast = brain

        self.stack = stack
        self.brain = brain
        self.pulls: dict = {}
        self._agents = weakref.WeakSet()
        self.speaker = speaker or Speaker(self.settings.tts_command, self.settings.piper_voice)
        self.scheduler = scheduler or Scheduler()
        self.audit = audit or AuditLog()
        self.out = out or (lambda text: print(f"\nRIYA: {text}\n", flush=True))
        self.memory = memory
        self.browser = BrowserSession(
            port=self.settings.browser_port, executable=self.settings.browser,
            headless=self.settings.browser_headless,
        )
        self.watchers = WatcherStore()
        self.ha = None

        if self.settings.ha_url and self.settings.ha_token:
            from riya.tools.builtin.home import HomeAssistant

            self.ha = HomeAssistant(self.settings.ha_url, self.settings.ha_token)

        self.tools = build_tools(
            self.settings, self.scheduler, self.speaker, self.deliver, memory,
            browser=self.browser, watchers=self.watchers, jarvis=self, ha=self.ha,
        )
        self.runner: SchedulerRunner | None = None
        self.watch_runner: WatcherRunner | None = None

    # -- output ----------------------------------------------------------

    def deliver(self, text: str) -> None:
        """Tell the user something, unprompted: print it, say it, notify."""

        self.out(text)

        if self.settings.speak_replies and self.speaker.available():
            self.speaker.speak(text)
        else:
            try:
                from riya.tools.builtin.desktop import notify_send

                notify_send("RIYA", text[:200])
            except Exception:
                pass

    # -- agents ----------------------------------------------------------

    def new_agent(self, confirm=None, on_event=None, max_steps=None, fast=False) -> Agent:
        agent = Agent(
            self.fast if fast else self.brain,
            self.tools,
            confirm=confirm,
            autonomy=self.settings.autonomy,
            max_steps=max_steps or self.settings.max_steps,
            audit=self.audit,
            memory=self.memory,
            on_event=on_event,
            vision=self.vision,
            site_of=lambda: self.browser.host,
        )
        agent.is_fast = fast
        self._agents.add(agent)

        if self.settings.user_name:
            agent.system_prompt += (
                f"\nThe user's name is {self.settings.user_name}."
            )

        return agent

    # -- scheduled work --------------------------------------------------

    def run_task(self, task) -> None:
        """Run a due task unattended: nobody is there to approve anything."""

        # Background checks use the small model: no need to wake the big one.
        result = self.new_agent(max_steps=15, fast=task.id == PROACTIVE_ID).run(task.goal)
        answer = result.answer.strip()

        if task.id == PROACTIVE_ID and answer.upper().startswith("NOTHING"):
            return

        # Tasks usually deliver through voice.say; only speak the closing
        # reply if the agent did not already.
        spoke = any(call["tool"] == "voice.say" for call in result.tool_calls)

        if answer and not spoke:
            self.deliver(answer)

    def start_background(self) -> None:
        if self.settings.proactive_minutes > 0:
            self.scheduler.add(
                PROACTIVE_GOAL,
                every_seconds=self.settings.proactive_minutes * 60,
                task_id=PROACTIVE_ID,
            )
        else:
            self.scheduler.cancel(PROACTIVE_ID)

        self.runner = SchedulerRunner(self.scheduler, self.run_task)
        self.runner.start()
        self.watch_runner = WatcherRunner(self.watchers, self.run_watch, Context(ha=self.ha))
        self.watch_runner.start()

    def run_watch(self, watcher, detail: str) -> None:
        """A watcher fired: act on it unattended."""

        goal = f"{watcher.goal}\n(What just happened: {detail}.)"
        result = self.new_agent(max_steps=15, fast=False).run(goal)
        answer = result.answer.strip()
        spoke = any(call["tool"] == "voice.say" for call in result.tool_calls)

        if answer and not spoke and not answer.upper().startswith("NOTHING"):
            self.deliver(answer)

    # -- changing models while running ----------------------------------

    def reload_models(self) -> None:
        stack = build_stack(self.settings)
        self.stack = stack
        self.brain, self.fast, self.vision = stack.brain, stack.fast, stack.vision

        for agent in list(self._agents):
            agent.brain = self.fast if getattr(agent, "is_fast", False) else self.brain
            agent.vision = self.vision

        if stack.embed is not None:
            install_embedder(stack.embed, self.settings)

    def apply_settings(self, key: str) -> None:
        """Make a changed setting take effect now."""

        if key in ("think", "num_ctx", "max_tools", "tool_mode", "model", "vision_model", "fast_model") \
                and self.stack is not None:
            self.reload_models()
        elif key == "max_steps":
            for agent in list(self._agents):
                agent.max_steps = self.settings.max_steps
        elif key == "proactive_minutes" and self.runner is not None:
            self.start_background_proactive()

    def start_background_proactive(self) -> None:
        if self.settings.proactive_minutes > 0:
            self.scheduler.add(PROACTIVE_GOAL, every_seconds=self.settings.proactive_minutes * 60,
                               task_id=PROACTIVE_ID)
        else:
            self.scheduler.cancel(PROACTIVE_ID)

    def stop_background(self) -> None:
        if self.watch_runner:
            self.watch_runner.stop()

        if self.runner:
            self.runner.stop()


def make_memory():
    try:
        from riya.ai.memory_integration import MemoryIntegration

        return MemoryIntegration()
    except Exception as error:
        print(f"(memory unavailable: {error})", file=sys.stderr)

        return None
