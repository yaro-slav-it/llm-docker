"""sim_apps.py — simulator actions that go through `xcrun simctl` (apps, logs, media, …).

Used by sim_ctl.py; each function takes the checked argument(s) and the device dict
({name, os, udid}), prints what it did and returns True on success. Paths the
caller names are confined: media must be a plain file in the dropbox, apps must
be a .app folder under ~/Projects or Xcode's DerivedData.
"""

from __future__ import annotations

import os
import plistlib
import re
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

from sim_shot import DROPBOX, IN_CONTAINER, slug

RECORD_PID = Path.home() / ".llm-docker" / "sim_recording.pid"
RECORD_MAX_S = 600  # a recording stops by itself after 10 minutes
APP_ROOTS = ("Projects/", "Library/Developer/Xcode/DerivedData/")
LOG_LINES_SHOWN = 60
STATUS_CLEAN = ["--time", "9:41", "--batteryState", "charged", "--batteryLevel", "100",
                "--cellularMode", "active", "--cellularBars", "4", "--wifiBars", "3", "--dataNetwork", "wifi"]
_RECORDER = """
import signal, subprocess, sys
p = subprocess.Popen(["xcrun", "simctl", "io", sys.argv[1], "recordVideo", "--codec", "h264", "--force", sys.argv[2]])
open(sys.argv[3], "w").write(f"{p.pid} {sys.argv[2]}\\n")
try:
    p.wait(timeout=int(sys.argv[4]))
except subprocess.TimeoutExpired:
    p.send_signal(signal.SIGINT)
    p.wait()
"""


def simctl(*args: str, stdin: str | None = None, timeout: int = 120) -> subprocess.CompletedProcess:
    return subprocess.run(["xcrun", "simctl", *args], input=stdin, capture_output=True, text=True, timeout=timeout)


def _ok(res: subprocess.CompletedProcess, what: str, device: dict) -> bool:
    if res.returncode != 0:
        sys.stderr.write(f"Error: sim_apps: {what} failed on {device['name']}: {res.stderr.strip()}\n")
        return False
    return True


def status_bar(mode: str, device: dict) -> bool:
    """`clean` → 9:41, full battery and bars (App Store look); `clear` → back to real."""
    args = ["override", *STATUS_CLEAN] if mode == "clean" else ["clear"]
    return _ok(simctl("status_bar", device["udid"], *args), f"status bar {mode}", device)


def clipboard(text: str, device: dict) -> bool:
    return _ok(simctl("pbcopy", device["udid"], stdin=text), "clipboard", device)


def open_url(url: str, device: dict) -> bool:
    return _ok(simctl("openurl", device["udid"], url), f"open {url}", device)


def location(where: str, device: dict) -> bool:
    """`lat,lon` → fake GPS there; `clear` → real location again."""
    args = ["clear"] if where == "clear" else ["set", where]
    return _ok(simctl("location", device["udid"], *args), f"location {where}", device)


def media_path(name: str) -> Path | None:
    """The dropbox file `name` when it is a real file there (no folders, no links)."""
    path = DROPBOX / name
    return path if "/" not in name and path.is_file() and not path.is_symlink() else None


def add_media(name: str, device: dict) -> bool:
    path = media_path(name)
    if path is None:
        sys.stderr.write(f"Error: sim_apps: {name} is not a file in the dropbox ({IN_CONTAINER})\n")
        return False
    return _ok(simctl("addmedia", device["udid"], str(path)), f"add {name} to photos", device)


def app_path(rel: str) -> Path | None:
    """~/<rel> when it is a .app folder under ~/Projects or DerivedData (no `..`)."""
    if ".." in rel.split("/") or not rel.startswith(APP_ROOTS) or not rel.endswith(".app"):
        return None
    path = Path.home() / rel
    return path if path.is_dir() else None


def install(rel: str, device: dict) -> bool:
    path = app_path(rel)
    if path is None:
        sys.stderr.write(f"Error: sim_apps: {rel} is not a .app folder under ~/{' or ~/'.join(APP_ROOTS)}\n")
        return False
    return _ok(simctl("install", device["udid"], str(path), timeout=240), f"install {path.name}", device)


def uninstall(bundle: str, device: dict) -> bool:
    return _ok(simctl("uninstall", device["udid"], bundle), f"uninstall {bundle}", device)


def _recording() -> tuple[int, str] | None:
    """(pid, mac path) of the running recording, None when none runs."""
    if not RECORD_PID.exists():
        return None
    pid, _, path = RECORD_PID.read_text().strip().partition(" ")
    try:
        os.kill(int(pid), 0)
    except (OSError, ValueError):
        RECORD_PID.unlink(missing_ok=True)
        return None
    return int(pid), path


def record(what: str, device: dict) -> bool:
    """`start` → video into the dropbox (stops itself after RECORD_MAX_S); `stop` → finish it."""
    running = _recording()
    if what == "start":
        if running:
            sys.stderr.write(f"Error: sim_apps: a recording is already running ({Path(running[1]).name})\n")
            return False
        DROPBOX.mkdir(parents=True, exist_ok=True)
        path = DROPBOX / f"sim_{time.strftime('%Y-%m-%d_%H-%M-%S')}_{slug(device['name'])}.mp4"
        subprocess.Popen([sys.executable, "-c", _RECORDER, device["udid"], str(path), str(RECORD_PID), str(RECORD_MAX_S)],
                         start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        print(f"recording to {IN_CONTAINER}/{path.name} (stops by itself after {RECORD_MAX_S // 60} min)")
        return True
    if not running:
        sys.stderr.write("Error: sim_apps: no recording is running\n")
        return False
    pid, path = running
    os.kill(pid, signal.SIGINT)
    for _ in range(40):
        time.sleep(0.25)
        if _recording() is None:
            break
    RECORD_PID.unlink(missing_ok=True)
    print(f"video: {IN_CONTAINER}/{Path(path).name}")
    return True


def executable(bundle: str, device: dict) -> str | None:
    """The app's process name (CFBundleExecutable) from simctl appinfo."""
    res = simctl("appinfo", device["udid"], bundle)
    if res.returncode != 0:
        return None
    m = re.search(r'CFBundleExecutable = "?([A-Za-z0-9 _.-]+?)"?;', res.stdout)
    if m:
        return m.group(1)
    try:
        return plistlib.loads(res.stdout.encode()).get("CFBundleExecutable")
    except Exception:
        return None


def logs(bundle: str, minutes: str, device: dict) -> bool:
    """The app's console log of the last `minutes` into the dropbox (tail printed) + its crash reports."""
    exe = executable(bundle, device)
    if not exe or not re.fullmatch(r"[A-Za-z0-9 _.-]{1,100}", exe):
        sys.stderr.write(f"Error: sim_apps: {bundle} is not installed on {device['name']}\n")
        return False
    res = simctl("spawn", device["udid"], "log", "show", "--last", f"{minutes}m", "--info", "--debug",
                 "--style", "compact", "--predicate", f'process == "{exe}"', timeout=180)
    if not _ok(res, f"log of {exe}", device):
        return False
    DROPBOX.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y-%m-%d_%H-%M-%S")
    out = DROPBOX / f"sim_log_{stamp}_{slug(exe)}.txt"
    out.write_text(res.stdout)
    lines = res.stdout.splitlines()
    print(f"full log: {IN_CONTAINER}/{out.name} ({len(lines)} lines, last {minutes} min)")
    print("\n".join(lines[-LOG_LINES_SHOWN:]))
    since = time.time() - int(minutes) * 60
    reports = Path.home() / "Library" / "Logs" / "DiagnosticReports"
    for crash in sorted(reports.glob(f"{exe}-*.ips")) if reports.is_dir() else []:
        if crash.stat().st_mtime >= since and not crash.is_symlink():
            shutil.copyfile(crash, DROPBOX / crash.name)
            print(f"crash report: {IN_CONTAINER}/{crash.name}")
    return True
