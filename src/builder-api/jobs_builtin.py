"""
jobs_builtin.py — the jobs every project gets for free, without config.

These used to live in a shared host toml as [jobs.*]. They are code now, so a
project's own file is the only config the daemon reads. A project can still
replace any of them by declaring a job with the same name — the project's
version wins (see config._resolve_project_view).

Kept as raw TOML-shaped tables rather than pre-built Job objects so they go
through the same parse_jobs() validation as user config: one code path, same
regex compilation, and a malformed constant fails at first parse instead of at
first request.
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from jobs import Job, parse_jobs

SIM_SHOT = str(Path(__file__).resolve().parent / "sim_shot.py")
SIM_CTL = str(Path(__file__).resolve().parent / "sim_ctl.py")
_POINT = {"regex": "^[0-9]{1,4}(\\.[0-9]{1,2})?$", "max_len": 7, "required": True,
          "description": "Screen point (0..9999, up to 2 decimals)"}

BUILTIN_JOBS_RAW: dict[str, dict] = {
    "git-status": {
        "command": "git",
        "args": ["status", "--short", "--porcelain"],
        "timeout_s": 10,
        "description": "Show working tree status (porcelain)",
    },
    "git-log": {
        "command": "git",
        "args": ["log", "--oneline", "-n", "{n}"],
        "timeout_s": 10,
        "description": "Last N commits, oneline format",
        "placeholders": {
            "n": {
                "regex": "^[1-9][0-9]?$",
                "max_len": 2,
                "required": True,
                "description": "Number of commits to show (1..99)",
            },
        },
    },
    "tree": {
        "command": "tree",
        "args": ["-L", "{depth}", "-a", "--gitignore"],
        "timeout_s": 10,
        "description": "Filesystem tree, N levels deep, respecting .gitignore",
        "placeholders": {
            "depth": {
                "regex": "^[1-5]$",
                "required": True,
                "description": "Tree depth 1..5",
            },
        },
    },
    # Host-side trash — the in-container rm-guard routes deletes here so files
    # land in the host trash (recoverable) instead of being destroyed through
    # the bind-mount. {path} is relative to project root (cwd=project_root);
    # the regex forbids a leading / and "..". execvp, no shell.
    #
    # `mutates_filesystem` is deliberately NOT set: rm-guard posts to /job/trash
    # without a confirmation header (src/docker/rm-guard.sh), so marking this as
    # mutating would make every delete inside a container fail. Leave it alone.
    "trash": {
        "command": "trash",
        "args": ["{path}"],
        "timeout_s": 20,
        "description": (
            "Move a path (relative to project root) to the host trash — recoverable"
        ),
        "placeholders": {
            "path": {
                "regex": "^(?!/)(?!.*\\.\\.)[A-Za-z0-9._/ @+-]+$",
                "max_len": 512,
                "required": True,
                "description": "Path relative to project root (no leading /, no ..)",
            },
        },
    },
    # iOS Simulator (macOS host): what's running, and screenshots of it into
    # the dropbox (/root/.llm-docker/dropbox/sim_*.png in the container).
    "sim-list": {
        "command": "python3",
        "args": [SIM_SHOT, "list"],
        "timeout_s": 30,
        "description": "Running iOS Simulators: name · OS · id",
    },
    "sim-shot": {
        "command": "python3",
        "args": [SIM_SHOT, "shot"],
        "timeout_s": 60,
        "description": "Screenshot every running iOS Simulator into the dropbox (prints the paths)",
    },
    # Drive the booted simulator through AXe (sim_ctl.py): read the screen,
    # tap, swipe, type, hardware buttons. Each value is its own argv element.
    "sim-ui": {
        "command": "python3",
        "args": [SIM_CTL, "ui"],
        "timeout_s": 60,
        "description": "The running iOS Simulator's screen elements, one line each: label · type · x,y w×h (full list saved to the dropbox)",
    },
    "sim-tap": {
        "command": "python3",
        "args": [SIM_CTL, "tap", "{x}", "{y}"],
        "timeout_s": 60,
        "description": "Tap a point on the running iOS Simulator (screen points, as in sim-ui)",
        "placeholders": {"x": _POINT, "y": _POINT},
    },
    "sim-tap-label": {
        "command": "python3",
        "args": [SIM_CTL, "tap-label", "{label}"],
        "timeout_s": 60,
        "description": "Tap the element with this accessibility label on the running iOS Simulator",
        "placeholders": {
            "label": {
                "regex": "^(?!-)[^\\x00-\\x1f\\x7f]{1,200}$",
                "max_len": 200,
                "required": True,
                "description": "Accessibility label, as sim-ui shows it (not starting with -)",
            },
        },
    },
    "sim-swipe": {
        "command": "python3",
        "args": [SIM_CTL, "swipe", "{x1}", "{y1}", "{x2}", "{y2}"],
        "timeout_s": 60,
        "description": "Swipe from (x1,y1) to (x2,y2) on the running iOS Simulator",
        "placeholders": {"x1": _POINT, "y1": _POINT, "x2": _POINT, "y2": _POINT},
    },
    "sim-type": {
        "command": "python3",
        "args": [SIM_CTL, "type", "{text}"],
        "timeout_s": 60,
        "description": "Type text into the focused field of the running iOS Simulator (US keyboard)",
        "placeholders": {
            "text": {
                "regex": "^(?!-)[ -~]{1,256}$",
                "max_len": 256,
                "required": True,
                "description": "Printable ASCII text, up to 256 characters, not starting with -",
            },
        },
    },
    "sim-button": {
        "command": "python3",
        "args": [SIM_CTL, "button", "{button}"],
        "timeout_s": 30,
        "description": "Press a hardware button on the running iOS Simulator",
        "placeholders": {
            "button": {
                "regex": "^(home|lock|side-button|siri)$",
                "required": True,
                "description": "home · lock · side-button · siri",
            },
        },
    },
    "sim-gesture": {
        "command": "python3",
        "args": [SIM_CTL, "gesture", "{preset}"],
        "timeout_s": 60,
        "description": "Scroll or edge-swipe on the running iOS Simulator",
        "placeholders": {
            "preset": {
                "regex": "^(scroll-(up|down|left|right)|swipe-from-(left|right|top|bottom)-edge)$",
                "required": True,
                "description": "scroll-up/down/left/right · swipe-from-left/right/top/bottom-edge",
            },
        },
    },
    "sim-tap-value": {
        "command": "python3",
        "args": [SIM_CTL, "tap-value", "{value}"],
        "timeout_s": 60,
        "description": "Tap the element showing this value (a field's placeholder or text) on the running iOS Simulator",
        "placeholders": {
            "value": {
                "regex": "^(?!-)[^\\x00-\\x1f\\x7f]{1,200}$",
                "max_len": 200,
                "required": True,
                "description": "The value as sim-ui shows it (not starting with -)",
            },
        },
    },
    "sim-hold": {
        "command": "python3",
        "args": [SIM_CTL, "hold", "{x}", "{y}", "{seconds}"],
        "timeout_s": 60,
        "description": "Long-press a point on the running iOS Simulator",
        "placeholders": {
            "x": _POINT,
            "y": _POINT,
            "seconds": {
                "regex": "^(0\\.[1-9]|[1-9](\\.[0-9])?|10)$",
                "required": True,
                "description": "How long to hold: 0.1..10 seconds",
            },
        },
    },
    "sim-key": {
        "command": "python3",
        "args": [SIM_CTL, "key", "{key}"],
        "timeout_s": 60,
        "description": "Press a key on the running iOS Simulator (clear = select all + delete)",
        "placeholders": {
            "key": {
                "regex": "^(delete|return|tab|escape|select-all|clear)$",
                "required": True,
                "description": "delete · return · tab · escape · select-all · clear",
            },
        },
    },
    "sim-launch": {
        "command": "python3",
        "args": [SIM_CTL, "launch", "{bundle}"],
        "timeout_s": 60,
        "description": "Start an installed app on the running iOS Simulator by its bundle id",
        "placeholders": {
            "bundle": {
                "regex": "^[A-Za-z0-9][A-Za-z0-9.-]{0,154}$",
                "max_len": 155,
                "required": True,
                "description": "Bundle id, e.g. com.apple.Preferences",
            },
        },
    },
    "sim-pick": {
        "command": "python3",
        "args": [SIM_CTL, "pick", "{name}"],
        "timeout_s": 30,
        "description": "Drive this simulator from now on when several run (name as sim-list shows it)",
        "placeholders": {
            "name": {
                "regex": "^(?!-)[A-Za-z0-9 ().,_-]{1,80}$",
                "max_len": 80,
                "required": True,
                "description": "Simulator name, e.g. iPhone 17",
            },
        },
    },
    "sim-steps": {
        "command": "python3",
        "args": [SIM_CTL, "steps", "{steps}"],
        "timeout_s": 300,
        "description": "Several simulator actions in a row, one screenshot at the end, e.g. \"tap 47 353; key clear; type 10\"",
        "placeholders": {
            "steps": {
                "regex": "^(?!-)[ -~]{1,1000}$",
                "max_len": 1000,
                "required": True,
                "description": "Actions separated by ; — tap, tap-label, tap-value, hold, swipe, type, key, button, gesture, launch (at most 20)",
            },
        },
    },
    "sim-terminate": {
        "command": "python3",
        "args": [SIM_CTL, "terminate", "{bundle}"],
        "timeout_s": 60,
        "description": "Close a running app on the iOS Simulator by its bundle id",
        "placeholders": {
            "bundle": {
                "regex": "^[A-Za-z0-9][A-Za-z0-9.-]{0,154}$",
                "max_len": 155,
                "required": True,
                "description": "Bundle id, e.g. com.apple.Preferences",
            },
        },
    },
    "sim-reboot": {
        "command": "python3",
        "args": [SIM_CTL, "reboot"],
        "timeout_s": 300,
        "description": "Restart the running iOS Simulator (shut down, boot, wait until ready)",
    },
    "sim-status-bar": {
        "command": "python3",
        "args": [SIM_CTL, "status-bar", "{mode}"],
        "timeout_s": 60,
        "description": "Simulator status bar: clean = 9:41 + full battery and bars (App Store screenshots), clear = real again",
        "placeholders": {
            "mode": {
                "regex": '^(clean|clear)$',
                "max_len": 5,
                "required": True,
                "description": "clean or clear",
            },
        },
    },
    "sim-clipboard": {
        "command": "python3",
        "args": [SIM_CTL, "clipboard", "{text}"],
        "timeout_s": 60,
        "description": "Put text on the iOS Simulator's clipboard",
        "placeholders": {
            "text": {
                "regex": '^[^\\x00-\\x1f\\x7f]{1,1000}$',
                "max_len": 1000,
                "required": True,
                "description": "Text to copy (one line)",
            },
        },
    },
    "sim-record": {
        "command": "python3",
        "args": [SIM_CTL, "record", "{what}"],
        "timeout_s": 60,
        "description": "Start or stop a screen video of the iOS Simulator into the dropbox (stops by itself after 10 min)",
        "placeholders": {
            "what": {
                "regex": '^(start|stop)$',
                "max_len": 5,
                "required": True,
                "description": "start or stop",
            },
        },
    },
    "sim-add-media": {
        "command": "python3",
        "args": [SIM_CTL, "add-media", "{file}"],
        "timeout_s": 60,
        "description": "Add a dropbox picture or video to the iOS Simulator's Photos library",
        "placeholders": {
            "file": {
                "regex": '^(?![.-])[A-Za-z0-9._ -]{1,150}\\.(png|jpe?g|heic|gif|mov|mp4|PNG|JPE?G|HEIC|GIF|MOV|MP4)$',
                "max_len": 160,
                "required": True,
                "description": "File name in the dropbox, e.g. pin.jpg",
            },
        },
    },
    "sim-location": {
        "command": "python3",
        "args": [SIM_CTL, "location", "{where}"],
        "timeout_s": 60,
        "description": "Fake the iOS Simulator's GPS position, or clear it",
        "placeholders": {
            "where": {
                "regex": '^(-?[0-9]{1,2}(\\.[0-9]{1,8})?,-?[0-9]{1,3}(\\.[0-9]{1,8})?|clear)$',
                "max_len": 25,
                "required": True,
                "description": "lat,lon (e.g. 37.7955,-122.4137) or clear",
            },
        },
    },
    "sim-install": {
        "command": "python3",
        "args": [SIM_CTL, "install", "{app}"],
        "timeout_s": 300,
        "description": "Install a built .app on the iOS Simulator (path under ~/Projects or Xcode DerivedData)",
        "mutates_filesystem": True,
        "placeholders": {
            "app": {
                "regex": '^(Projects|Library/Developer/Xcode/DerivedData)/[A-Za-z0-9._ /+-]{1,400}\\.app$',
                "max_len": 450,
                "required": True,
                "description": "Path below the Mac home folder, ending in .app",
            },
        },
    },
    "sim-uninstall": {
        "command": "python3",
        "args": [SIM_CTL, "uninstall", "{bundle}"],
        "timeout_s": 60,
        "description": "Remove an app and all its data from the iOS Simulator",
        "mutates_filesystem": True,
        "placeholders": {
            "bundle": {
                "regex": '^[A-Za-z0-9][A-Za-z0-9.-]{0,154}$',
                "max_len": 155,
                "required": True,
                "description": "Bundle id, e.g. com.apple.Preferences",
            },
        },
    },
    "sim-open-url": {
        "command": "python3",
        "args": [SIM_CTL, "open-url", "{url}"],
        "timeout_s": 60,
        "description": "Open a link or deep link in the iOS Simulator (not file://)",
        "placeholders": {
            "url": {
                "regex": '^(?![Ff][Ii][Ll][Ee]:)[A-Za-z][A-Za-z0-9+.-]{0,30}://[!-~]{1,1000}$',
                "max_len": 1040,
                "required": True,
                "description": "URL, e.g. myapp://pins/12 or https://example.com",
            },
        },
    },
    "sim-logs": {
        "command": "python3",
        "args": [SIM_CTL, "logs", "{bundle}", "{minutes}"],
        "timeout_s": 240,
        "description": "An iOS Simulator app's console log of the last N minutes (full copy + crash reports into the dropbox)",
        "placeholders": {
            "bundle": {
                "regex": '^[A-Za-z0-9][A-Za-z0-9.-]{0,154}$',
                "max_len": 155,
                "required": True,
                "description": "Bundle id, e.g. com.apple.Preferences",
            },
            "minutes": {
                "regex": '^([1-9]|[1-5][0-9]|60)$',
                "max_len": 2,
                "required": True,
                "description": "1..60",
            },
        },
    },
}

_CACHE: Optional[dict[str, Job]] = None


def builtin_jobs() -> dict[str, Job]:
    """Parsed built-ins, validated once. Returns a fresh dict each call so a
    caller merging project jobs over it never mutates the cache."""
    global _CACHE
    if _CACHE is None:
        _CACHE = parse_jobs(BUILTIN_JOBS_RAW, file_label="<built-in>")
    return dict(_CACHE)
