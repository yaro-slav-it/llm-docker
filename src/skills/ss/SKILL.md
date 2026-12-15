---
name: ss
description: Open Yaro's latest screenshot, clipboard image, dropped file or screen recording from the llm-docker companion app's dropbox folder. Use on "/ss", "/ss 3", "see last screenshot", "look at my screenshot", "check the screenshot", "clipboard image", "file I dropped", "last dropped file", "see the recording", "screenshot the simulator", "how does the app look in the simulator", "tap / click / type / scroll in the simulator", "test the app in the simulator".
---

# /ss — see the latest things in the dropbox

Everything the macOS companion app catches lands in `/root/.llm-docker/dropbox/` (same folder as `~/.llm-docker/dropbox` on the Mac). The time in every name sorts oldest → newest.

| What | Name |
|---|---|
| Region screenshot (Cmd+Shift+1) | `ss_YYYY-MM-DD_HH-MM-SS.png` |
| Window screenshot | `win_YYYY-MM-DD_HH-MM-SS.png` |
| Whole screen (one per display) | `full_YYYY-MM-DD_HH-MM-SS_1.png` |
| Clipboard image | `clip_YYYY-MM-DD_HH-MM-SS.png` |
| iOS Simulator (Builder API job `sim-shot`) | `sim_YYYY-MM-DD_HH-MM-SS_<device>.png` |
| File dropped on the menu icon | `drop_YYYY-MM-DD_HH-MM-SS_<original name>` |
| Screen recording | `rec_YYYY-MM-DD_HH-MM-SS/` with the `.mov` and `frames/001.png …` |

## Steps

1. Pick what Yaro means:
   - "last screenshot" / "my screenshot" / "clipboard image" → the newest of `ss_*`, `win_*`, `full_*`, `clip_*`, `sim_*`.
   - "the simulator" / "screenshot the simulator" / "how does the app look" → take a fresh one yourself: `POST /job/sim-shot` on your Builder API, wait for it (`GET /build_status?id=…&wait=30`), Read the path it prints. `POST /job/sim-list` tells whether a simulator is running at all.
   - "click / tap / type / scroll in the simulator" → drive it with the Builder API jobs: `POST /job/<name>` with body `{"params": {…}}`. `sim-ui` (no params) lists every element (label · type · x,y w×h) and saves the full list to `sim_ui_*.txt`. Actions: `sim-launch` {bundle}, `sim-terminate` {bundle}, `sim-reboot` (no params, ~30–60 s), `sim-logs` {bundle, minutes: 1–60} (app console log + crash reports into the dropbox: check this FIRST when the app misbehaves), `sim-open-url` {url} (deep links), `sim-location` {where: lat,lon or clear}, `sim-add-media` {file: a file you put in the dropbox}, `sim-clipboard` {text}, `sim-record` {what: start/stop → .mp4 in the dropbox}, `sim-status-bar` {mode: clean/clear}, `sim-install` {app: path below the Mac home ending .app} and `sim-uninstall` {bundle} (both need `X-Mutation-Confirmed: yes`; uninstall wipes the app's data, so ask Yaro first), `sim-tap-label` {label}, `sim-tap-value` {value} (a field's placeholder), `sim-tap` {x, y}, `sim-hold` {x, y, seconds}, `sim-swipe` {x1, y1, x2, y2}, `sim-type` {text}, `sim-key` {key: delete/return/tab/escape/select-all/clear}, `sim-gesture` {preset: scroll-down…}, `sim-button` {button: home…}, `sim-steps` {steps: "tap 47 353; key clear; type 10"} for several in a row. Every action prints `screen: <path>` — Read that screenshot to see the result (no separate sim-shot needed). Typing adds to a field: `key clear` first. Tap by label when it is unique (first match wins), else by x,y from `sim-ui`. Screenshots are scaled (1000 px tall), so a spot read off a picture is NOT a tap point: prefer `sim-ui` positions, or multiply by screen-points ÷ picture-pixels (iPhone 17: 402 ÷ 460 ≈ 0.874). Several simulators → `sim-pick` {name}.
   - "file I dropped" / "last dropped file" → the newest `drop_*`.
   - "the recording" → the newest `rec_*/` folder.
   - plain `/ss N` (default 1) → the newest N entries of any kind.
2. List the newest N by name: `ls -1 /root/.llm-docker/dropbox | sort -t_ -k2 | tail -n N` (or with the prefix, e.g. `ls -1d /root/.llm-docker/dropbox/drop_* | tail -n 1`).
3. Open each one with the Read tool: images so you see them, text/code files so you read them. A dropped folder → list it, then read what matters.
4. A recording → Read about 8 frames spread evenly over `frames/`, then more if the bug needs it.
5. Reply in one or two short sentences with what it shows, then carry on with what Yaro asked about it.

## If nothing is there

- Folder missing → say: "Dropbox folder isn't mounted — relaunch cld/ocd." Stop.
- Folder empty (or no file of the asked kind) → say: "Nothing in the dropbox yet — take a screenshot (Cmd+Shift+1) or drop a file on the menu icon." Stop.

Never look in other folders as a fallback.
