"""Unit tests for sim_apps.py and the new sim_ctl actions — path confinement and value rules."""

from __future__ import annotations

import sim_apps
import sim_ctl


def test_app_path_stays_in_projects_or_derived_data(tmp_path, monkeypatch):
    monkeypatch.setattr(sim_apps.Path, "home", lambda: tmp_path)
    (tmp_path / "Projects" / "x" / "build" / "X.app").mkdir(parents=True)
    assert sim_apps.app_path("Projects/x/build/X.app") == tmp_path / "Projects/x/build/X.app"
    assert sim_apps.app_path("Projects/../Desktop/X.app") is None
    assert sim_apps.app_path("Desktop/X.app") is None
    assert sim_apps.app_path("Projects/x/build/missing.app") is None


def test_media_must_be_a_plain_dropbox_file(tmp_path, monkeypatch):
    monkeypatch.setattr(sim_apps, "DROPBOX", tmp_path)
    (tmp_path / "pin.jpg").write_bytes(b"x")
    (tmp_path / "link.jpg").symlink_to(tmp_path / "pin.jpg")
    assert sim_apps.media_path("pin.jpg") == tmp_path / "pin.jpg"
    assert sim_apps.media_path("link.jpg") is None
    assert sim_apps.media_path("../pin.jpg") is None
    assert sim_apps.media_path("none.jpg") is None


def test_new_values_are_checked():
    assert sim_ctl.valid("location", ["37.7955,-122.4137"])
    assert sim_ctl.valid("location", ["-33.86,151.2"])
    assert not sim_ctl.valid("location", ["Jones St"])
    assert sim_ctl.valid("open-url", ["purpletech://pins/12"])
    assert not sim_ctl.valid("open-url", ["file:///etc/passwd"])
    assert not sim_ctl.valid("open-url", ["FILE:///etc/passwd"])
    assert sim_ctl.valid("install", ["Library/Developer/Xcode/DerivedData/P-abc/Build/Products/Debug-iphonesimulator/P.app"])
    assert not sim_ctl.valid("install", ["/Users/x/Projects/P.app"])
    assert sim_ctl.valid("add-media", ["pin photo.JPG"])
    assert not sim_ctl.valid("add-media", ["../x.jpg"])
    assert not sim_ctl.valid("add-media", ["script.sh"])
    assert sim_ctl.valid("logs", ["com.x.app", "15"])
    assert not sim_ctl.valid("logs", ["com.x.app", "61"])
    assert sim_ctl.valid("status-bar", ["clean"]) and not sim_ctl.valid("status-bar", ["dirty"])
    assert sim_ctl.valid("clipboard", ["-- hi; there"])


def test_steps_take_new_actions_but_not_logs():
    assert sim_ctl.parse_steps("record start; open-url myapp://a/b; clipboard hello world; record stop") == [
        ("record", ["start"]), ("open-url", ["myapp://a/b"]), ("clipboard", ["hello world"]), ("record", ["stop"])]
    assert sim_ctl.parse_steps("logs com.x.app 5") is None
