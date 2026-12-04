"""Apply a verified update after the packaged application exits."""
import base64
from pathlib import Path
import os
import plistlib
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic, sleep

from .config import SETTINGS_DIR
from .updates import check_digest


def _literal(value):
    return "'" + str(value).replace("'", "''") + "'"


def schedule(ready):
    if ready is None:
        return False
    update, package = ready
    executable = os.environ.get("INSTANT_TRANSMISSION_LAUNCHER")
    if not executable:
        return False
    parent = Path(executable).parent
    if sys.platform == "darwin":
        app = parent.parent.parent
        if app.suffix != ".app" or not os.access(app.parent, os.W_OK):
            return False
        project = Path(__file__).resolve().parents[1]
        subprocess.Popen([sys.executable, str(project / "run.py"), "--apply-update",
                          str(app), str(package), str(os.getpid()), update.version, update.digest],
                         start_new_session=True)
        return True
    if sys.platform == "win32" and os.access(parent, os.W_OK):
        # The independent PowerShell process waits for the launcher and Python
        # before replacing the executable. File.Replace keeps a backup.
        log_path = _literal(SETTINGS_DIR / "update.log")
        script = f"""
$ErrorActionPreference = 'Stop'
try {{
    $source = {_literal(package)}
    $target = {_literal(executable)}
    $sha = (Get-FileHash -LiteralPath $source -Algorithm SHA256).Hash.ToLowerInvariant()
    if ($sha -ne {_literal(update.digest)}) {{ throw 'Update checksum mismatch' }}
    Wait-Process -Id {os.getpid()} -Timeout 30 -ErrorAction SilentlyContinue
    Wait-Process -Id {os.getppid()} -Timeout 30 -ErrorAction SilentlyContinue
    $staged = $target + '.next'
    Copy-Item -LiteralPath $source -Destination $staged -Force
    [IO.File]::Replace($staged, $target, $target + '.previous', $true)
    'Update installed.' | Set-Content -LiteralPath {log_path}
}} catch {{
    $_.Exception.Message | Set-Content -LiteralPath {log_path}
}}
"""
        encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
        shell = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
        subprocess.Popen([str(shell), "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],
                         creationflags=subprocess.CREATE_NO_WINDOW | subprocess.DETACHED_PROCESS)
        return True
    return False


def install_mac(app, package, parent, version, digest):
    if not re.fullmatch(r"[0-9a-f]{64}", digest) or not check_digest(package, digest):
        raise ValueError("Update checksum mismatch")
    deadline = monotonic() + 30
    while monotonic() < deadline:
        try:
            os.kill(parent, 0)
        except ProcessLookupError:
            break
        sleep(0.2)
    else:
        raise TimeoutError("Instant Transmission is still running")

    backup = app.with_name(app.name + ".previous")
    with TemporaryDirectory(prefix=".instant-update-", dir=app.parent) as temp:
        root = Path(temp)
        mount = root / "mount"
        mount.mkdir()
        subprocess.run(["/usr/bin/hdiutil", "attach", "-readonly", "-nobrowse",
                        "-mountpoint", str(mount), str(package)], check=True, capture_output=True)
        try:
            original = plistlib.loads((app / "Contents/Info.plist").read_bytes())
            candidate = mount / "Instant Transmission.app"
            new = plistlib.loads((candidate / "Contents/Info.plist").read_bytes())
            if (original["CFBundleIdentifier"] != new["CFBundleIdentifier"]
                    or new["CFBundleShortVersionString"] != version):
                raise ValueError("Update bundle identity did not match")
            staged = root / app.name
            subprocess.run(["/usr/bin/ditto", str(candidate), str(staged)], check=True, capture_output=True)
            subprocess.run(["/usr/bin/codesign", "--verify", "--deep", "--strict", str(staged)],
                           check=True, capture_output=True)
            # Move the former bundle to a unique rollback location. Do not
            # overwrite or remove a previous copy the user may have saved.
            number = 1
            while backup.exists():
                number += 1
                backup = app.with_name(f"{app.name}.previous-{number}")
            app.rename(backup)
            try:
                staged.rename(app)
            except OSError:
                backup.rename(app)
                raise
        finally:
            subprocess.run(["/usr/bin/hdiutil", "detach", str(mount)], capture_output=True)


def run(args):
    try:
        app, package, pid, version, digest = args
        install_mac(Path(app), Path(package), int(pid), version, digest)
        (SETTINGS_DIR / "update.log").write_text("Update installed.\n", encoding="utf-8")
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
        (SETTINGS_DIR / "update.log").write_text(f"Update failed: {exc}\n", encoding="utf-8")
