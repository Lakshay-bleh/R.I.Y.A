"""Windows 10/11: PowerShell, ctypes, winreg, WMI/CIM, netsh, winget.

Everything that needs the registry goes through winreg (imported lazily so
this module imports fine on Linux and macOS for the tests).
"""

from __future__ import annotations

import os
import re
import tempfile
from xml.sax.saxutils import escape

from riya.osctl.base import (
    POWER_ACTIONS,
    OSBackend,
    OSControlError,
    Unsupported,
    parse_schedule,
    safe_name,
)

RUN_KEY = r"HKCU\Software\Microsoft\Windows\CurrentVersion\Run"
THEME_KEY = r"HKCU\Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
ENV_KEY = r"HKCU\Environment"

POWERSHELL_PREFIX = ["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command"]


def q(text) -> str:
    """Single-quote a value for PowerShell."""

    return "'" + str(text).replace("'", "''") + "'"


AUDIO_TYPE = r"""
Add-Type -TypeDefinition @'
using System.Runtime.InteropServices;
[Guid("5CDF2C82-841E-4546-9722-0CF74078229A"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IAudioEndpointVolume {
  int f(); int g(); int h(); int i();
  int SetMasterVolumeLevelScalar(float fLevel, System.Guid pguidEventContext);
  int j();
  int GetMasterVolumeLevelScalar(out float pfLevel);
  int k(); int l(); int m(); int n();
  int SetMute([MarshalAs(UnmanagedType.Bool)] bool bMute, System.Guid pguidEventContext);
  int GetMute(out bool pbMute);
}
[Guid("D666063F-1587-4E43-81F1-B948E807363F"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IMMDevice { int Activate(ref System.Guid id, int clsCtx, int activationParams, out IAudioEndpointVolume aev); }
[Guid("A95664D2-9614-4F35-A746-DE8DB63617E6"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IMMDeviceEnumerator { int f(); int GetDefaultAudioEndpoint(int dataFlow, int role, out IMMDevice endpoint); }
[ComImport, Guid("BCDE0395-E52F-46F6-8D0C-D7B0A1C9C0AF")] class MMDeviceEnumeratorComObject { }
public class Audio {
  static IAudioEndpointVolume Vol() {
    var enumerator = new MMDeviceEnumeratorComObject() as IMMDeviceEnumerator;
    IMMDevice dev = null;
    Marshal.ThrowExceptionForHR(enumerator.GetDefaultAudioEndpoint(0, 1, out dev));
    IAudioEndpointVolume epv = null;
    var epvid = typeof(IAudioEndpointVolume).GUID;
    Marshal.ThrowExceptionForHR(dev.Activate(ref epvid, 23, 0, out epv));
    return epv;
  }
  public static float Volume {
    get { float v = -1; Marshal.ThrowExceptionForHR(Vol().GetMasterVolumeLevelScalar(out v)); return v; }
    set { Marshal.ThrowExceptionForHR(Vol().SetMasterVolumeLevelScalar(value, System.Guid.Empty)); }
  }
  public static bool Mute {
    get { bool m; Marshal.ThrowExceptionForHR(Vol().GetMute(out m)); return m; }
    set { Marshal.ThrowExceptionForHR(Vol().SetMute(value, System.Guid.Empty)); }
  }
}
'@
"""

USER32_TYPE = r"""
Add-Type -TypeDefinition @'
using System; using System.Runtime.InteropServices;
public class Win32 {
  [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr h, int cmd);
  [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr h);
  [DllImport("user32.dll")] public static extern bool MoveWindow(IntPtr h, int x, int y, int w, int ht, bool repaint);
  [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr h, out RECT r);
  [StructLayout(LayoutKind.Sequential)] public struct RECT { public int Left, Top, Right, Bottom; }
}
'@
"""

RADIO_PRELUDE = r"""
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
Function Await($WinRtTask, $ResultType) { $asTask = $asTaskGeneric.MakeGenericMethod($ResultType); $netTask = $asTask.Invoke($null, @($WinRtTask)); $netTask.Wait(-1) | Out-Null; $netTask.Result }
[Windows.Devices.Radios.Radio,Windows.System.Devices,ContentType=WindowsRuntime] | Out-Null
[Windows.Devices.Radios.RadioAccessStatus,Windows.System.Devices,ContentType=WindowsRuntime] | Out-Null
Await ([Windows.Devices.Radios.Radio]::RequestAccessAsync()) ([Windows.Devices.Radios.RadioAccessStatus]) | Out-Null
$radios = Await ([Windows.Devices.Radios.Radio]::GetRadiosAsync()) ([System.Collections.Generic.IReadOnlyList[Windows.Devices.Radios.Radio]])
$bt = $radios | Where-Object { $_.Kind -eq 'Bluetooth' }
if (-not $bt) { throw 'No Bluetooth radio found' }
"""

HIVES = {
    "HKCU": "HKEY_CURRENT_USER",
    "HKEY_CURRENT_USER": "HKEY_CURRENT_USER",
    "HKLM": "HKEY_LOCAL_MACHINE",
    "HKEY_LOCAL_MACHINE": "HKEY_LOCAL_MACHINE",
    "HKCR": "HKEY_CLASSES_ROOT",
    "HKEY_CLASSES_ROOT": "HKEY_CLASSES_ROOT",
    "HKU": "HKEY_USERS",
    "HKEY_USERS": "HKEY_USERS",
}


class WindowsBackend(OSBackend):
    name = "windows"

    # Tests replace these two to avoid the real winreg / ctypes.windll.
    winreg_module = None
    ctypes_module = None

    def ps(self, script: str, timeout: float = 60, input: str | None = None) -> str:
        return self.exec([*POWERSHELL_PREFIX, script], timeout=timeout, input=input)

    # -- registry --------------------------------------------------------

    def _winreg(self):
        if self.winreg_module is not None:
            return self.winreg_module

        try:
            import winreg

            return winreg

        except ImportError as error:
            raise Unsupported("The registry is only available on Windows.") from error

    def _split_key(self, path: str):
        winreg = self._winreg()
        head, _, rest = path.replace("/", "\\").partition("\\")
        hive = HIVES.get(head.upper())

        if hive is None:
            raise OSControlError(
                f"Unknown registry hive '{head}'. Use HKCU, HKLM, HKCR or HKU."
            )

        return getattr(winreg, hive), rest

    def registry_read(self, path: str, name: str | None = None):
        winreg = self._winreg()
        hive, sub = self._split_key(path)

        try:
            with winreg.OpenKey(hive, sub, 0, winreg.KEY_READ) as key:
                if name is not None:
                    value, kind = winreg.QueryValueEx(key, name)

                    return {"name": name, "value": value, "type": kind}

                values = []
                index = 0

                while True:
                    try:
                        entry = winreg.EnumValue(key, index)

                    except OSError:
                        break

                    values.append({"name": entry[0], "value": entry[1], "type": entry[2]})
                    index += 1

                return values

        except FileNotFoundError as error:
            raise OSControlError(f"Registry key or value not found: {path} {name or ''}") from error

        except PermissionError as error:
            raise OSControlError(f"Access denied reading {path}") from error

    def registry_write(self, path: str, name: str, value, kind: str = "REG_SZ") -> str:
        winreg = self._winreg()
        hive, sub = self._split_key(path)
        kind = kind.upper()

        if kind not in ("REG_SZ", "REG_EXPAND_SZ", "REG_DWORD", "REG_QWORD", "REG_MULTI_SZ"):
            raise OSControlError(f"Unsupported registry type {kind}")

        if kind in ("REG_DWORD", "REG_QWORD"):
            value = int(value)

        elif kind == "REG_MULTI_SZ" and isinstance(value, str):
            value = value.split("\n")

        try:
            with winreg.CreateKeyEx(hive, sub, 0, winreg.KEY_SET_VALUE) as key:
                winreg.SetValueEx(key, name, 0, getattr(winreg, kind), value)

        except PermissionError as error:
            raise OSControlError(f"Access denied writing {path} (try an admin session)") from error

        return f"Set {path}\\{name} ({kind})"

    # -- audio / display -------------------------------------------------

    def volume_get(self) -> dict:
        out = self.ps(AUDIO_TYPE + "\n'{0}|{1}' -f [Audio]::Volume, [Audio]::Mute")
        level, _, muted = out.strip().partition("|")

        return {"volume": round(float(level.replace(",", ".")) * 100), "muted": muted.strip().lower() == "true"}

    def volume_set(self, level: int) -> dict:
        level = self.clamp(level)
        self.ps(AUDIO_TYPE + f"\n[Audio]::Volume = {level / 100:.2f}")

        return {"volume": level}

    def mute_set(self, muted: bool) -> dict:
        self.ps(AUDIO_TYPE + f"\n[Audio]::Mute = ${'true' if muted else 'false'}")

        return {"muted": bool(muted)}

    def brightness_get(self) -> dict:
        out = self.ps(
            "(Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightness)"
            ".CurrentBrightness"
        )

        if not out.strip():
            raise Unsupported("This display has no software brightness control.")

        return {"brightness": int(out.strip().splitlines()[0])}

    def brightness_set(self, level: int) -> dict:
        level = max(1, self.clamp(level))
        self.ps(
            "Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightnessMethods "
            f"| Invoke-CimMethod -MethodName WmiSetBrightness -Arguments @{{Timeout=1; Brightness={level}}}"
        )

        return {"brightness": level}

    def display_info(self) -> list:
        out = self.ps(
            "Get-CimInstance Win32_VideoController | Select-Object Name,"
            "CurrentHorizontalResolution,CurrentVerticalResolution,CurrentRefreshRate "
            "| ConvertTo-Json -Compress"
        )

        return [
            {
                "name": item.get("Name"),
                "width": item.get("CurrentHorizontalResolution"),
                "height": item.get("CurrentVerticalResolution"),
                "refresh_hz": item.get("CurrentRefreshRate"),
            }
            for item in self.json_out(out)
        ]

    # -- wifi / bluetooth ------------------------------------------------

    WIFI_NAME = "Wi-Fi"

    def wifi_status(self) -> dict:
        out = self.exec(["netsh", "interface", "show", "interface", f"name={self.WIFI_NAME}"])

        return {"enabled": bool(re.search(r"Administrative state:\s*Enabled", out, re.I))}

    def wifi_set(self, enabled: bool) -> dict:
        self.exec(
            ["netsh", "interface", "set", "interface", f"name={self.WIFI_NAME}",
             f"admin={'enabled' if enabled else 'disabled'}"]
        )

        return {"enabled": bool(enabled)}

    def wifi_list(self) -> list:
        out = self.exec(["netsh", "wlan", "show", "networks", "mode=bssid"], timeout=45)
        networks = []
        current = None

        for line in out.splitlines():
            line = line.strip()
            ssid = re.match(r"SSID\s+\d+\s*:\s*(.*)", line)

            if ssid:
                current = {"ssid": ssid.group(1).strip(), "signal": None, "security": None}
                networks.append(current)

            elif current is not None:
                key, _, value = line.partition(":")
                key, value = key.strip().lower(), value.strip()

                if key == "authentication":
                    current["security"] = value

                elif key == "signal" and current["signal"] is None:
                    current["signal"] = int(value.rstrip("%")) if value.rstrip("%").isdigit() else None

        return [n for n in networks if n["ssid"]]

    def wifi_connect(self, ssid: str, password: str | None = None) -> str:
        if password:
            xml = (
                '<?xml version="1.0"?><WLANProfile xmlns="http://www.microsoft.com/networking/WLAN/profile/v1">'
                f"<name>{escape(ssid)}</name><SSIDConfig><SSID><name>{escape(ssid)}</name></SSID></SSIDConfig>"
                "<connectionType>ESS</connectionType><connectionMode>auto</connectionMode>"
                "<MSM><security><authEncryption><authentication>WPA2PSK</authentication>"
                "<encryption>AES</encryption><useOneX>false</useOneX></authEncryption>"
                f"<sharedKey><keyType>passPhrase</keyType><protected>false</protected><keyMaterial>{escape(password)}</keyMaterial></sharedKey>"
                "</security></MSM></WLANProfile>"
            )
            handle, path = tempfile.mkstemp(suffix=".xml")

            try:
                with os.fdopen(handle, "w", encoding="utf-8") as file:
                    file.write(xml)

                self.exec(["netsh", "wlan", "add", "profile", f"filename={path}"])

            finally:
                # The profile file holds the password in clear text.
                try:
                    os.remove(path)
                except OSError:
                    pass

        self.exec(["netsh", "wlan", "connect", f"name={ssid}"], timeout=45)

        return f"Connecting to {ssid}"

    def bluetooth_status(self) -> dict:
        out = self.ps(RADIO_PRELUDE + "\n$bt.State")

        return {"enabled": out.strip().lower() == "on"}

    def bluetooth_set(self, enabled: bool) -> dict:
        state = "On" if enabled else "Off"
        self.ps(
            RADIO_PRELUDE
            + f"\nAwait ($bt.SetStateAsync('{state}')) ([Windows.Devices.Radios.RadioAccessStatus]) | Out-Null"
        )

        return {"enabled": bool(enabled)}

    def bluetooth_list(self) -> list:
        out = self.ps(
            "Get-PnpDevice -Class Bluetooth | Select-Object FriendlyName,Status,InstanceId "
            "| ConvertTo-Json -Compress"
        )

        return [
            {"name": item.get("FriendlyName"), "status": item.get("Status"), "address": item.get("InstanceId")}
            for item in self.json_out(out)
        ]

    def bluetooth_connect(self, device: str) -> str:
        raise Unsupported(
            "Windows has no command to connect a Bluetooth device. "
            "Pair it once in Settings > Bluetooth; paired audio devices reconnect on their own."
        )

    # -- power / theme ---------------------------------------------------

    def power(self, action: str) -> str:
        commands = {
            "lock": ["rundll32.exe", "user32.dll,LockWorkStation"],
            "sleep": ["rundll32.exe", "powrprof.dll,SetSuspendState", "0,1,0"],
            "hibernate": ["shutdown", "/h"],
            "restart": ["shutdown", "/r", "/t", "10"],
            "shutdown": ["shutdown", "/s", "/t", "10"],
        }

        if action not in POWER_ACTIONS:
            raise OSControlError(f"Unknown power action '{action}'")

        self.exec(commands[action])

        return f"{action} requested"

    def theme_get(self) -> dict:
        try:
            value = self.registry_read(THEME_KEY, "AppsUseLightTheme")["value"]

        except OSControlError:
            value = 1

        return {"mode": "light" if value else "dark"}

    def theme_set(self, mode: str) -> dict:
        if mode not in ("dark", "light"):
            raise OSControlError("mode must be 'dark' or 'light'")

        flag = 1 if mode == "light" else 0

        for name in ("AppsUseLightTheme", "SystemUsesLightTheme"):
            self.registry_write(THEME_KEY, name, flag, "REG_DWORD")

        return {"mode": mode}

    def wallpaper_set(self, path: str) -> str:
        path = os.path.abspath(path)
        ctypes_mod = self.ctypes_module

        if ctypes_mod is None:
            import ctypes as ctypes_mod

        # SPI_SETDESKWALLPAPER = 20; update + broadcast = 3
        ok = ctypes_mod.windll.user32.SystemParametersInfoW(20, 0, path, 3)

        if not ok:
            raise OSControlError("Windows refused to change the wallpaper")

        return f"Wallpaper set to {path}"

    # -- windows ---------------------------------------------------------

    def window_list(self) -> list:
        out = self.ps(
            "Get-Process | Where-Object { $_.MainWindowTitle } | "
            "Select-Object Id,ProcessName,MainWindowTitle | ConvertTo-Json -Compress"
        )

        return [
            {"id": item["Id"], "process": item["ProcessName"], "title": item["MainWindowTitle"]}
            for item in self.json_out(out)
        ]

    def _window_action(self, title: str, body: str) -> str:
        script = (
            USER32_TYPE
            + f"\n$ps = Get-Process | Where-Object {{ $_.MainWindowTitle -like ('*' + {q(title)} + '*') }}\n"
            + "if (-not $ps) { throw 'No window matches' }\n"
            + "$p = $ps | Select-Object -First 1\n$h = $p.MainWindowHandle\n"
            + body
        )

        try:
            return self.ps(script).strip()

        except OSControlError as error:
            if "No window matches" in str(error):
                raise OSControlError(f"No window matches '{title}'") from error

            raise

    def window_focus(self, title: str) -> str:
        self._window_action(title, "[Win32]::ShowWindow($h, 9) | Out-Null; [Win32]::SetForegroundWindow($h) | Out-Null")

        return f"Focused '{title}'"

    def window_move(self, title, x, y, width=None, height=None) -> str:
        size = (
            f"$w = {int(width)}; $ht = {int(height)}"
            if width and height
            else "$r = New-Object Win32+RECT; [Win32]::GetWindowRect($h, [ref]$r) | Out-Null; "
            "$w = $r.Right - $r.Left; $ht = $r.Bottom - $r.Top"
        )
        self._window_action(
            title, f"{size}; [Win32]::MoveWindow($h, {int(x)}, {int(y)}, $w, $ht, $true) | Out-Null"
        )

        return f"Moved '{title}'"

    def window_minimize(self, title: str) -> str:
        self._window_action(title, "[Win32]::ShowWindow($h, 6) | Out-Null")

        return f"Minimized '{title}'"

    def window_close(self, title: str) -> str:
        self._window_action(title, "$p.CloseMainWindow() | Out-Null")

        return f"Asked '{title}' to close"

    # -- startup / services / env ---------------------------------------

    def startup_list(self) -> list:
        return [
            {"name": item["name"], "command": item["value"]}
            for item in self.registry_read(RUN_KEY)
        ]

    def startup_add(self, name: str, command: str) -> str:
        self.registry_write(RUN_KEY, safe_name(name), command)

        return f"'{name}' will start at login"

    def startup_remove(self, name: str) -> str:
        winreg = self._winreg()
        hive, sub = self._split_key(RUN_KEY)

        try:
            with winreg.OpenKey(hive, sub, 0, winreg.KEY_SET_VALUE) as key:
                winreg.DeleteValue(key, name)

        except FileNotFoundError as error:
            raise OSControlError(f"No startup entry named '{name}'") from error

        return f"Removed '{name}' from startup"

    def service_list(self, scope: str = "system") -> list:
        out = self.ps(
            "Get-Service | Select-Object Name,DisplayName,Status | ConvertTo-Json -Compress"
        )

        return [
            {"name": item["Name"], "description": item["DisplayName"], "active": str(item["Status"])}
            for item in self.json_out(out)
        ]

    def service_control(self, name: str, action: str, scope: str = "system") -> str:
        verb = {"start": "Start-Service", "stop": "Stop-Service", "restart": "Restart-Service"}.get(action)

        if verb is None:
            raise OSControlError("action must be start, stop or restart")

        self.ps(f"{verb} -Name {q(name)} -ErrorAction Stop")

        return f"{action} {name}: done"

    def env_get(self, name: str) -> dict:
        try:
            value = self.registry_read(ENV_KEY, name)["value"]

        except OSControlError:
            value = os.environ.get(name)

        return {"name": name, "value": value}

    def _broadcast_env(self) -> None:
        # Tell running programs the environment changed (best effort).
        try:
            self.ps(
                "$sig='[DllImport(\"user32.dll\",SetLastError=true,CharSet=CharSet.Auto)] "
                "public static extern IntPtr SendMessageTimeout(IntPtr h,uint m,UIntPtr w,string l,uint f,uint t,out UIntPtr r);'; "
                "Add-Type -MemberDefinition $sig -Name W -Namespace N; $r=[UIntPtr]::Zero; "
                "[N.W]::SendMessageTimeout([IntPtr]0xffff,0x1A,[UIntPtr]::Zero,'Environment',2,5000,[ref]$r) | Out-Null",
                timeout=15,
            )

        except OSControlError:
            pass

    def env_set(self, name: str, value: str) -> str:
        self.registry_write(ENV_KEY, name, value, "REG_EXPAND_SZ" if "%" in value else "REG_SZ")
        self._broadcast_env()

        return f"{name} saved for your user account (new programs will see it)"

    def env_unset(self, name: str) -> str:
        winreg = self._winreg()
        hive, sub = self._split_key(ENV_KEY)

        try:
            with winreg.OpenKey(hive, sub, 0, winreg.KEY_SET_VALUE) as key:
                winreg.DeleteValue(key, name)

        except FileNotFoundError as error:
            raise OSControlError(f"{name} is not set") from error

        self._broadcast_env()

        return f"{name} removed"

    # -- packages --------------------------------------------------------

    def package_manager(self) -> str:
        self.need("winget", "Install 'App Installer' from the Microsoft Store.")

        return "winget"

    def package_list(self, query: str | None = None) -> list:
        self.package_manager()
        cmd = ["winget", "list", "--accept-source-agreements"]

        if query:
            cmd += ["--query", query]

        out = self.exec(cmd, timeout=120)
        rows = []
        header_seen = False

        for line in out.splitlines():
            if set(line.strip()) == {"-"}:
                header_seen = True
                continue

            if header_seen and line.strip():
                rows.append({"entry": line.strip()})

        return rows[:200]

    def package_install(self, name: str) -> str:
        self.package_manager()
        self.exec(
            ["winget", "install", "--id", name, "-e", "--silent",
             "--accept-package-agreements", "--accept-source-agreements"],
            timeout=1200,
        )

        return f"Installed {name}"

    def package_uninstall(self, name: str) -> str:
        self.package_manager()
        self.exec(["winget", "uninstall", "--id", name, "-e", "--silent"], timeout=600)

        return f"Uninstalled {name}"

    # -- clipboard / notify / screenshot -----------------------------------

    def clipboard_get(self) -> str:
        return self.ps("Get-Clipboard -Raw")

    def clipboard_set(self, text: str) -> str:
        self.ps("[Console]::InputEncoding = [Text.Encoding]::UTF8; [Console]::In.ReadToEnd() | Set-Clipboard", input=text)

        return f"Copied {len(text)} characters"

    def notify(self, title: str, message: str) -> str:
        self.ps(
            "Add-Type -AssemblyName System.Windows.Forms; Add-Type -AssemblyName System.Drawing; "
            "$n = New-Object System.Windows.Forms.NotifyIcon; "
            "$n.Icon = [System.Drawing.SystemIcons]::Information; $n.Visible = $true; "
            f"$n.ShowBalloonTip(5000, {q(title)}, {q(message)}, [System.Windows.Forms.ToolTipIcon]::Info); "
            "Start-Sleep -Seconds 6; $n.Dispose()",
            timeout=30,
        )

        return "Notification sent"

    def screenshot(self, path: str) -> str:
        path = os.path.abspath(path)
        self.ps(
            "Add-Type -AssemblyName System.Windows.Forms; Add-Type -AssemblyName System.Drawing; "
            "$b = [System.Windows.Forms.SystemInformation]::VirtualScreen; "
            "$bmp = New-Object System.Drawing.Bitmap $b.Width, $b.Height; "
            "$g = [System.Drawing.Graphics]::FromImage($bmp); "
            "$g.CopyFromScreen($b.Left, $b.Top, 0, 0, $bmp.Size); "
            f"$bmp.Save({q(path)}, [System.Drawing.Imaging.ImageFormat]::Png); $g.Dispose(); $bmp.Dispose()"
        )

        return path

    def media(self, action: str) -> str:
        from riya.osctl.base import MEDIA_ACTIONS

        if action not in MEDIA_ACTIONS:
            raise OSControlError(f"action must be one of {', '.join(MEDIA_ACTIONS)}")

        key = {"play": 179, "pause": 179, "play_pause": 179, "stop": 178, "next": 176, "previous": 177}[action]
        self.ps(f"(New-Object -ComObject WScript.Shell).SendKeys([char]{key})", timeout=15)

        return action

    # -- scheduled tasks ---------------------------------------------------

    def task_list(self) -> list:
        out = self.exec(["schtasks", "/Query", "/FO", "CSV", "/NH"], timeout=60)
        tasks = []

        for line in out.splitlines():
            cells = [cell.strip('"') for cell in line.split('","')]

            if len(cells) >= 3:
                tasks.append({"name": cells[0].lstrip('"'), "next_run": cells[1], "status": cells[2]})

        return tasks

    def task_create(self, name: str, command: str, schedule: str) -> str:
        name = safe_name(name)
        spec = parse_schedule(schedule)
        cmd = ["schtasks", "/Create", "/F", "/TN", f"RIYA\\{name}", "/TR", command]

        if spec["kind"] == "minutes":
            cmd += ["/SC", "MINUTE", "/MO", str(spec["minutes"])]

        elif spec["kind"] == "daily":
            cmd += ["/SC", "DAILY", "/ST", f"{spec['hour']:02d}:{spec['minute']:02d}"]

        elif spec["kind"] == "logon":
            cmd += ["/SC", "ONLOGON"]

        else:
            raise OSControlError("Windows tasks accept 'every N minutes', 'daily at HH:MM' or 'at logon'.")

        self.exec(cmd)

        return f"Task '{name}' scheduled ({schedule})"

    def task_delete(self, name: str) -> str:
        self.exec(["schtasks", "/Delete", "/F", "/TN", f"RIYA\\{safe_name(name)}"])

        return f"Task '{name}' deleted"
