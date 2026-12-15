"""sim_shot.py — the running iOS Simulators, and screenshots of them.

Built-in Builder API jobs (jobs_builtin.py) run it on the Mac:
    sim_shot.py list   every booted simulator: name · OS · id (none → says so);
                       the picked one (sim_ctl.py pick) is marked and listed first
    sim_shot.py shot   a screenshot of every booted simulator into the dropbox
                       (~/.llm-docker/dropbox/sim_<time>_<device>.png), scaled to
                       SHOT_MAX_PX on its long side; prints each path as the
                       container sees it
Uses Apple's `xcrun simctl` (and `sips` to scale), so no clicks and no Screen
Recording permission.
Exit codes: 0 ok, 1 simctl failed, 3 no simulator running (shot only).
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import time
from pathlib import Path

DROPBOX = Path.home() / ".llm-docker" / "dropbox"
PICKED = Path.home() / ".llm-docker" / "sim_picked"  # name of the simulator to drive
SHOT_MAX_PX = 1000  # long side of a screenshot; full size is ~2600 px
IN_CONTAINER = "/root/.llm-docker/dropbox"
EXIT_NONE = 3


def _simctl(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["xcrun", "simctl", *args], capture_output=True, text=True, timeout=60)


def runtime_label(runtime: str) -> str:
    """com.apple.CoreSimulator.SimRuntime.iOS-18-2 → iOS 18.2"""
    tail = runtime.rsplit(".", 1)[-1]
    os_name, _, version = tail.partition("-")
    return f"{os_name} {version.replace('-', '.')}".strip()


def parse_booted(raw: str) -> list[dict]:
    """Booted devices from `simctl list devices booted -j`: name, os, udid."""
    data = json.loads(raw)
    out = []
    for runtime, devices in sorted((data.get("devices") or {}).items()):
        for d in devices:
            if d.get("state") == "Booted":
                out.append({"name": d.get("name", "?"), "os": runtime_label(runtime), "udid": d.get("udid", "")})
    return out


def slug(name: str) -> str:
    """Device name safe for a file name: "iPhone 16 Pro" → iPhone-16-Pro."""
    return re.sub(r"[^A-Za-z0-9]+", "-", name).strip("-")[:40] or "simulator"


def picked_first(devices: list[dict], picked: str) -> list[dict]:
    """The picked simulator (by name) first, the rest in their order."""
    return sorted(devices, key=lambda d: d["name"] != picked)


def booted() -> list[dict]:
    """Booted simulators, the picked one first."""
    res = _simctl("list", "devices", "booted", "-j")
    if res.returncode != 0:
        sys.stderr.write(f"Error: sim_shot: simctl list failed: {res.stderr.strip()}\n")
        sys.exit(1)
    picked = PICKED.read_text().strip() if PICKED.exists() else ""
    return picked_first(parse_booted(res.stdout), picked)


def shoot(d: dict) -> str | None:
    """One scaled screenshot of device `d` into the dropbox; its container path, None on failure."""
    DROPBOX.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y-%m-%d_%H-%M-%S")
    path = DROPBOX / f"sim_{stamp}_{slug(d['name'])}.png"
    n = 2
    while path.exists():
        path = DROPBOX / f"sim_{stamp}_{slug(d['name'])}_{n}.png"
        n += 1
    res = _simctl("io", d["udid"], "screenshot", str(path))
    if res.returncode != 0:
        sys.stderr.write(f"Error: sim_shot: screenshot of {d['name']} failed: {res.stderr.strip()}\n")
        return None
    scaled = subprocess.run(["sips", "-Z", str(SHOT_MAX_PX), str(path)], capture_output=True, text=True, timeout=30)
    if scaled.returncode != 0:
        sys.stderr.write(f"Error: sim_shot: could not scale {path.name}: {scaled.stderr.strip()}\n")
    return f"{IN_CONTAINER}/{path.name}"


def shot(devices: list[dict]) -> int:
    failed = 0
    for d in devices:
        got = shoot(d)
        if got is None:
            failed += 1
            continue
        print(f"{d['name']} ({d['os']}): {got}")
    return 1 if failed else 0


def main(argv: list[str]) -> int:
    if argv not in (["list"], ["shot"]):
        sys.stderr.write("usage: sim_shot.py list|shot\n")
        return 2
    devices = booted()
    if argv == ["list"]:
        if not devices:
            print("no iOS Simulator running")
        picked = PICKED.read_text().strip() if PICKED.exists() else ""
        for d in devices:
            mark = "  ← picked" if d["name"] == picked else ""
            print(f"{d['name']} · {d['os']} · {d['udid']}{mark}")
        return 0
    if not devices:
        print("no iOS Simulator running — nothing to screenshot")
        return EXIT_NONE
    return shot(devices)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
