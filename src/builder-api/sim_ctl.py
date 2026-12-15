"""sim_ctl.py — drive the running iOS Simulator: read the screen, tap, type, keys, apps.

Built-in Builder API jobs (jobs_builtin.py) run it on the Mac. It drives the
picked simulator (`pick`), else the first booted one, through the AXe
command-line tool (https://github.com/cameroncooke/AXe) and `xcrun simctl`:
    sim_ctl.py ui                      every element, one line each: label · type · x,y w×h
                                       (also saved in full to the dropbox)
    sim_ctl.py tap <x> <y>             tap a point (screen points, as in `ui`)
    sim_ctl.py tap-label <label>       tap the element with that accessibility label
    sim_ctl.py tap-value <value>       tap the element showing that value (placeholder or text)
    sim_ctl.py hold <x> <y> <seconds>  long-press a point
    sim_ctl.py swipe <x1> <y1> <x2> <y2>
    sim_ctl.py type <text>             type into the focused field
    sim_ctl.py key <name>              delete · return · tab · escape · select-all · clear (select-all + delete)
    sim_ctl.py button <name>           home · lock · side-button · siri
    sim_ctl.py gesture <preset>        scroll-up/down/left/right · swipe-from-left/right/top/bottom-edge
    sim_ctl.py launch <bundle-id>      start an installed app
    sim_ctl.py terminate <bundle-id>   close a running app
    sim_ctl.py reboot                  shut the simulator down and boot it again (waits until ready)
    sim_ctl.py status-bar <clean|clear>  9:41 + full battery/bars (App Store shots), or back to real
    sim_ctl.py clipboard <text>        put text on the simulator's clipboard
    sim_ctl.py record <start|stop>     screen video into the dropbox (stops by itself after 10 min)
    sim_ctl.py add-media <file>        add a dropbox picture/video to the Photos library
    sim_ctl.py location <lat,lon|clear>  fake GPS position, or back to real
    sim_ctl.py install <path>          install a .app (path under ~/Projects or Xcode DerivedData)
    sim_ctl.py uninstall <bundle-id>   remove an app and its data
    sim_ctl.py open-url <url>          open a link or deep link (not file://)
    sim_ctl.py logs <bundle-id> <minutes>  the app's console log + crash reports into the dropbox
    sim_ctl.py pick <name>             drive this simulator from now on (by name, as sim-list shows)
    sim_ctl.py steps "<a>; <b>; …"     several of the actions above in a row, e.g.
                                       "tap 47 353; key clear; type 10" (no ui/pick/logs/steps inside)
Every action but ui/pick/logs ends with a scaled screenshot (path printed as "screen: …")
taken SETTLE_S after it, so the result is on screen. Each value is checked here
(same rules as the jobs) and reaches AXe as its own argv element: no shell.
Exit codes: 0 ok, 1 action failed, 2 bad usage, 3 no simulator running, 4 AXe missing.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import time

import sim_apps
from sim_shot import DROPBOX, IN_CONTAINER, PICKED, booted, shoot

EXIT_NONE = 3
EXIT_NO_AXE = 4
SETTLE_S = 1.5  # wait after an action before its screenshot
STEP_GAP_S = 0.5  # wait between the actions of `steps`
MAX_STEPS = 20

_POINT = r"[0-9]{1,4}(\.[0-9]{1,2})?"
_BUNDLE = r"[A-Za-z0-9][A-Za-z0-9.-]{0,154}"
_TEXT = r"(?!-)[^\x00-\x1f\x7f]{1,200}"
ARGS: dict[str, list[str]] = {
    "ui": [],
    "tap": [_POINT, _POINT],
    "tap-label": [_TEXT],
    "tap-value": [_TEXT],
    "hold": [_POINT, _POINT, r"(0\.[1-9]|[1-9](\.[0-9])?|10)"],
    "swipe": [_POINT, _POINT, _POINT, _POINT],
    "type": [r"(?!-)[ -~]{1,256}"],
    "key": [r"delete|return|tab|escape|select-all|clear"],
    "button": [r"home|lock|side-button|siri"],
    "gesture": [r"scroll-(up|down|left|right)|swipe-from-(left|right|top|bottom)-edge"],
    "launch": [_BUNDLE],
    "terminate": [_BUNDLE],
    "reboot": [],
    "status-bar": [r"clean|clear"],
    "clipboard": [r"[^\x00-\x1f\x7f]{1,1000}"],
    "record": [r"start|stop"],
    "add-media": [r"(?![.-])[A-Za-z0-9._ -]{1,150}\.(png|jpe?g|heic|gif|mov|mp4|PNG|JPE?G|HEIC|GIF|MOV|MP4)"],
    "location": [r"-?[0-9]{1,2}(\.[0-9]{1,8})?,-?[0-9]{1,3}(\.[0-9]{1,8})?|clear"],
    "install": [r"(Projects|Library/Developer/Xcode/DerivedData)/[A-Za-z0-9._ /+-]{1,400}\.app"],
    "uninstall": [_BUNDLE],
    "open-url": [r"(?![Ff][Ii][Ll][Ee]:)[A-Za-z][A-Za-z0-9+.-]{0,30}://[!-~]{1,1000}"],
    "logs": [_BUNDLE, r"[1-9]|[1-5][0-9]|60"],
    "pick": [r"(?!-)[A-Za-z0-9 ().,_-]{1,80}"],
    "steps": [r"(?!-)[ -~]{1,1000}"],
}
ONE_TEXT_ARG = {"tap-label", "tap-value", "type", "key", "button", "gesture", "launch", "terminate", "pick",
                "status-bar", "clipboard", "record", "add-media", "location", "install", "uninstall", "open-url"}
NOT_IN_STEPS = {"ui", "pick", "logs", "steps"}
NO_SHOT = {"ui", "pick", "logs"}
APPS = {"status-bar": sim_apps.status_bar, "clipboard": sim_apps.clipboard, "record": sim_apps.record,
        "add-media": sim_apps.add_media, "location": sim_apps.location, "install": sim_apps.install,
        "uninstall": sim_apps.uninstall, "open-url": sim_apps.open_url, "logs": sim_apps.logs}
SIMCTL = {"launch": [["launch", "{udid}", "{arg}"]],
          "terminate": [["terminate", "{udid}", "{arg}"]],
          "reboot": [["shutdown", "{udid}"], ["boot", "{udid}"], ["bootstatus", "{udid}", "-b"]]}
KEYS = {"delete": ["key", "42"], "return": ["key", "40"], "tab": ["key", "43"], "escape": ["key", "41"],
        "select-all": ["key-combo", "--modifiers", "227", "--key", "4"]}


def valid(action: str, args: list[str]) -> bool:
    """`args` fit `action` (count and each value's rule)."""
    rules = ARGS.get(action)
    return rules is not None and len(rules) == len(args) and all(
        re.fullmatch(rule, arg) for rule, arg in zip(rules, args))


def axe_calls(action: str, args: list[str], udid: str) -> list[list[str]]:
    """The AXe command lines (without the `axe` itself) for one action."""
    if action == "ui":
        cmds = [["describe-ui"]]
    elif action == "tap":
        cmds = [["tap", "-x", args[0], "-y", args[1]]]
    elif action == "tap-label":
        cmds = [["tap", "--label", args[0]]]
    elif action == "tap-value":
        cmds = [["tap", "--value", args[0]]]
    elif action == "hold":
        cmds = [["tap", "-x", args[0], "-y", args[1], "--hold", args[2]]]
    elif action == "swipe":
        cmds = [["swipe", "--start-x", args[0], "--start-y", args[1], "--end-x", args[2], "--end-y", args[3]]]
    elif action == "type":
        cmds = [["type", args[0]]]
    elif action == "key":
        cmds = [KEYS["select-all"], KEYS["delete"]] if args[0] == "clear" else [KEYS[args[0]]]
    else:
        cmds = [[action, args[0]]]
    return [c + ["--udid", udid] for c in cmds]


def simctl_calls(action: str, args: list[str], udid: str) -> list[list[str]]:
    """The `xcrun simctl` command lines for launch / terminate / reboot."""
    arg = args[0] if args else ""
    return [["xcrun", "simctl", *[w.replace("{udid}", udid).replace("{arg}", arg) for w in c]] for c in SIMCTL[action]]


def parse_steps(spec: str) -> list[tuple[str, list[str]]] | None:
    """`"tap 1 2; key clear; type hello world"` → [(action, args)…]; None if any step is bad."""
    steps = []
    for raw in [p.strip() for p in spec.split(";") if p.strip()]:
        action, _, rest = raw.partition(" ")
        args = [rest.strip()] if action in ONE_TEXT_ARG else rest.split()
        if action in NOT_IN_STEPS or not valid(action, args):
            return None
        steps.append((action, args))
    return steps if 0 < len(steps) <= MAX_STEPS else None


def ui_lines(raw: str) -> list[str]:
    """AXe's describe-ui JSON → one line per element that has a label or value."""
    out: list[str] = []

    def walk(node: dict) -> None:
        text = node.get("AXLabel") or node.get("AXValue") or node.get("title")
        f = node.get("frame") or {}
        if text:
            kind = node.get("type") or node.get("role") or "?"
            out.append(f"{text} · {kind} · {f.get('x', 0):.0f},{f.get('y', 0):.0f} "
                       f"{f.get('width', 0):.0f}×{f.get('height', 0):.0f}")
        for child in node.get("children") or []:
            walk(child)

    for root in json.loads(raw):
        walk(root)
    return out


def show_ui(raw: str) -> None:
    """Saves the element list to the dropbox (full) and prints it (the job log may cut it)."""
    lines = ui_lines(raw) or ["no labelled elements on screen"]
    DROPBOX.mkdir(parents=True, exist_ok=True)
    path = DROPBOX / f"sim_ui_{time.strftime('%Y-%m-%d_%H-%M-%S')}.txt"
    path.write_text("\n".join(lines) + "\n")
    print(f"full list: {IN_CONTAINER}/{path.name} ({len(lines)} elements)")
    print("\n".join(lines))


def run(axe: str, action: str, args: list[str], device: dict) -> bool:
    """One action on `device`; prints its output. False when it failed."""
    if action in APPS:
        return APPS[action](*args, device)
    if action in SIMCTL:
        for cmd in simctl_calls(action, args, device["udid"]):
            res = subprocess.run(cmd, capture_output=True, text=True, timeout=240)
            if res.returncode != 0:
                sys.stderr.write(f"Error: sim_ctl: simctl {cmd[2]} failed on {device['name']}: {res.stderr.strip()}\n")
                return False
        return True
    for cmd in axe_calls(action, args, device["udid"]):
        res = subprocess.run([axe, *cmd], capture_output=True, text=True, timeout=60)
        if res.returncode != 0:
            sys.stdout.write(res.stdout)
            sys.stderr.write(f"Error: sim_ctl: axe {cmd[0]} failed on {device['name']}: {res.stderr.strip()}\n")
            return False
        if action == "ui":
            show_ui(res.stdout)
        else:
            sys.stdout.write(res.stdout)
    return True


def pick(name: str, devices: list[dict]) -> int:
    if name not in {d["name"] for d in devices}:
        sys.stderr.write(f"Error: sim_ctl: no running simulator named {name!r} — running: "
                         f"{', '.join(d['name'] for d in devices) or 'none'}\n")
        return 1
    PICKED.parent.mkdir(parents=True, exist_ok=True)
    PICKED.write_text(name + "\n")
    print(f"picked {name}")
    return 0


def main(argv: list[str]) -> int:
    if not argv or not valid(argv[0], argv[1:]):
        sys.stderr.write(__doc__.split("\n\n")[1] + "\n")
        return 2
    action, args = argv[0], argv[1:]
    steps = parse_steps(args[0]) if action == "steps" else [(action, args)]
    if steps is None:
        sys.stderr.write("Error: sim_ctl: bad steps — use e.g. \"tap 47 353; key clear; type 10\" "
                         f"(at most {MAX_STEPS}, no ui/pick/logs/steps inside)\n")
        return 2
    axe = shutil.which("axe")
    if not axe:
        sys.stderr.write("Error: sim_ctl: AXe is not installed on the Mac — run: brew install cameroncooke/axe/axe\n")
        return EXIT_NO_AXE
    devices = booted()
    if not devices:
        print("no iOS Simulator running")
        return EXIT_NONE
    if action == "pick":
        return pick(args[0], devices)
    device = devices[0]
    if len(devices) > 1:
        print(f"{len(devices)} simulators running — using {device['name']} ({device['os']})")
    for i, (step, step_args) in enumerate(steps):
        if i:
            time.sleep(STEP_GAP_S)
        if not run(axe, step, step_args, device):
            return 1
        if step not in NO_SHOT:
            print(f"ok: {step} {' '.join(step_args)}")
    if action in NO_SHOT:
        return 0
    time.sleep(SETTLE_S)
    got = shoot(device)
    if got:
        print(f"screen: {got}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
