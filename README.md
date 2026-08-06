# JARVIS

Cross-platform AI Command Line Assistant.

## Download a prebuilt binary

Every push to `main` builds a standalone executable for Windows, Linux and macOS.
No Python install is needed to run it.

1. Open the **Actions** tab on GitHub.
2. Click the most recent green **Build & Release JARVIS** run.
3. Scroll to the **Artifacts** box at the bottom and download the file for your OS.

GitHub always serves artifacts as a `.zip`, so unzip it first.

| OS | Artifact | Run it |
| --- | --- | --- |
| Windows | `JARVIS-windows.exe` | double-click, or `.\JARVIS-windows.exe` |
| Linux | `JARVIS-linux` | `chmod +x JARVIS-linux && ./JARVIS-linux` |
| macOS | `JARVIS-macos` | `chmod +x JARVIS-macos && ./JARVIS-macos` |

Tagged releases (`git tag v1.0.0 && git push --tags`) additionally attach these
binaries to a GitHub Release.

> On macOS the binary is unsigned, so Gatekeeper will block the first launch.
> Allow it under *System Settings → Privacy & Security*, or run
> `xattr -d com.apple.quarantine JARVIS-macos`.

## Development setup

One command creates the virtualenv and installs everything.

**Linux / macOS**

```bash
./setup.sh
```

**Windows (PowerShell)**

```powershell
.\setup.ps1
```

Then start it:

```bash
.venv/bin/jarvis          # Linux / macOS
.venv\Scripts\jarvis.exe  # Windows
```

Pass `--build` (`-Build` on PowerShell) to also produce the standalone binary in `dist/`.

> Never commit `.venv/`. A virtualenv contains absolute paths and OS-specific
> layouts (`bin/` on Linux, `Scripts/` on Windows), so a committed one is
> broken for everyone else. It is in `.gitignore` for this reason.

## Dependencies

`requirements.txt` holds the runtime dependencies and is the single source of
truth — `pyproject.toml` reads it, so adding a dependency in one place is enough.
`requirements-dev.txt` adds the build and test tooling.

## Tests

```bash
.venv/bin/pytest tests -q
```
