import sys

import pytest

from riya.osctl.base import OSControlError, Unsupported
from riya.tools.api import ToolAPI
from riya.tools.builtin import OSControlTool, create_oscontrol_tools
from riya.tools.registry import ToolRegistry
from riya.tools.safety import RiskLevel, SafetyPolicy, is_dangerous, risk_of


class Backend:
    def __init__(self):
        self.calls = []

    def __getattr__(self, name):
        def method(*args, **kwargs):
            self.calls.append((name, args, kwargs))

            return {"called": name}

        return method


class Pointer:
    def __init__(self):
        self.calls = []

    def write(self, text, interval=0):
        self.calls.append(("write", text))

    def hotkey(self, *keys):
        self.calls.append(("hotkey", keys))

    def moveTo(self, x, y):
        self.calls.append(("moveTo", x, y))

    def click(self, **kwargs):
        self.calls.append(("click", kwargs))


@pytest.fixture
def setup():
    backend = Backend()
    pointer = Pointer()
    tools = {t.name: t for t in create_oscontrol_tools(OSControlTool(backend, pointer))}

    return tools, backend, pointer


def test_the_documented_capability_set_is_present(setup):
    tools, _, _ = setup
    expected = {
        "os.volume_get", "os.volume_set", "os.mute", "os.brightness_get", "os.brightness_set", "os.wifi_status",
        "os.wifi_set", "os.wifi_list", "os.wifi_connect", "os.bluetooth_status", "os.bluetooth_set",
        "os.bluetooth_list", "os.bluetooth_connect", "os.lock", "os.power", "os.theme_get", "os.theme_set",
        "os.wallpaper_set", "os.display_info", "os.windows_list", "os.window_focus", "os.window_move",
        "os.window_minimize", "os.window_close", "os.startup_list", "os.startup_add", "os.startup_remove",
        "os.services_list", "os.service_control", "os.env_get", "os.env_set", "os.registry_read",
        "os.registry_write", "os.gsettings_get", "os.gsettings_set", "os.packages_list", "os.package_install",
        "os.package_uninstall", "os.clipboard_get", "os.clipboard_set", "os.notify", "os.screenshot",
        "os.type_text", "os.press_key", "os.mouse_move", "os.mouse_click", "os.tasks_list", "os.task_create",
        "os.task_delete", "os.network_info", "os.battery", "os.run"}

    assert expected <= set(tools)


@pytest.mark.parametrize("name", ["os.power", "os.run", "os.registry_write", "os.package_install",
                                  "os.package_uninstall", "os.service_control", "os.env_set", "os.window_close",
                                  "os.task_create", "os.startup_add"])
def test_destructive_tools_are_dangerous(setup, name):
    assert is_dangerous(setup[0][name])


@pytest.mark.parametrize("name", ["os.type_text", "os.press_key", "os.mouse_move", "os.mouse_click"])
def test_input_control_is_gated_by_capability_and_confirmation(setup, name):
    tool = setup[0][name]

    assert "input:control" in tool.metadata.capabilities and is_dangerous(tool)


@pytest.mark.parametrize("name", ["os.volume_get", "os.battery", "os.wifi_list", "os.registry_read",
                                  "os.windows_list", "os.network_info"])
def test_read_tools_are_safe(setup, name):
    assert risk_of(setup[0][name]) == RiskLevel.SAFE


def test_every_tool_declares_an_explicit_risk_and_a_schema(setup):
    for tool in setup[0].values():
        assert tool.metadata.risk in ("safe", "low", "moderate", "dangerous"), tool.name
        assert tool.input_schema["type"] == "object"


def test_dangerous_os_tools_do_not_run_without_approval(setup):
    tools, backend, _ = setup
    registry = ToolRegistry()
    registry.register_all(tools.values())
    api = ToolAPI(registry=registry, safety=SafetyPolicy())

    blocked = api.execute("os.power", action="shutdown")
    allowed = api.execute("os.volume_set", level=30)

    assert not blocked.success and "not been approved" in blocked.error
    assert allowed.success and backend.calls == [("volume_set", (30,), {})]


def test_approved_dangerous_tool_runs(setup):
    tools, backend, _ = setup
    registry = ToolRegistry()
    registry.register_all(tools.values())
    safety = SafetyPolicy(confirm=lambda tool: True)

    assert ToolAPI(registry=registry, safety=safety).execute("os.power", action="restart").success
    assert backend.calls == [("power", ("restart",), {})]


def test_power_tool_rejects_lock_and_unknown_actions(setup):
    tools, _, _ = setup

    with pytest.raises(OSControlError):
        tools["os.power"].execute(action="lock")
    with pytest.raises(OSControlError):
        tools["os.power"].execute(action="explode")
    tools["os.lock"].execute()


def test_keyboard_and_mouse_drive_pyautogui(setup):
    tools, _, pointer = setup

    tools["os.type_text"].execute(text="hello")
    tools["os.press_key"].execute(keys="ctrl + l")
    tools["os.mouse_move"].execute(x=10, y=20)
    tools["os.mouse_click"].execute(x=1, y=2, button="right", clicks=9)

    assert pointer.calls == [("write", "hello"), ("hotkey", ("ctrl", "l")), ("moveTo", 10, 20),
                             ("click", {"button": "right", "clicks": 3, "x": 1, "y": 2})]
    with pytest.raises(OSControlError):
        tools["os.mouse_click"].execute(button="laser")
    with pytest.raises(OSControlError):
        tools["os.press_key"].execute(keys=" + ")


def test_missing_pyautogui_gives_an_install_hint(monkeypatch):
    import builtins

    real = builtins.__import__
    monkeypatch.setattr(builtins, "__import__",
                        lambda n, *a, **k: (_ for _ in ()).throw(ImportError(n)) if n == "pyautogui" else real(n, *a, **k))

    with pytest.raises(Unsupported, match="pyautogui"):
        OSControlTool(Backend()).type_text("x")


def test_os_run_executes_and_captures_output():
    tool = OSControlTool(Backend())
    result = tool.run(f'"{sys.executable}" -c "print(6*7)"', shell="powershell" if sys.platform == "win32" else "sh")

    assert result["exit_code"] == 0 and result["stdout"].strip() == "42"


def test_os_run_reports_nonzero_exit_and_timeout():
    tool = OSControlTool(Backend())
    shell = "cmd" if sys.platform == "win32" else "sh"

    assert tool.run("exit 3", shell=shell)["exit_code"] == 3
    with pytest.raises(OSControlError, match="timed out"):
        tool.run(f'"{sys.executable}" -c "import time; time.sleep(5)"', shell=shell, timeout=1)


def test_os_run_rejects_unknown_shell_and_never_allowed():
    tool = OSControlTool(Backend())

    with pytest.raises(OSControlError, match="shell must be"):
        tool.run("echo hi", shell="fish")
    with pytest.raises(OSControlError, match="never allowed"):
        tool.run("rm -rf /", shell="sh")


def test_screenshot_defaults_to_temp_file(setup):
    tools, backend, _ = setup
    tools["os.screenshot"].execute()

    assert backend.calls[0][0] == "screenshot" and backend.calls[0][1][0].endswith("riya-screenshot.png")
