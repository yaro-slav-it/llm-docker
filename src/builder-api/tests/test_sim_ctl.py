"""Unit tests for sim_ctl.py — simulator actions → checked AXe command lines."""

from __future__ import annotations

import sim_ctl


def test_tap_swipe_hold_args():
    assert sim_ctl.axe_calls("tap", ["10", "20.5"], "U") == [["tap", "-x", "10", "-y", "20.5", "--udid", "U"]]
    assert sim_ctl.axe_calls("swipe", ["1", "2", "3", "4"], "U") == [
        ["swipe", "--start-x", "1", "--start-y", "2", "--end-x", "3", "--end-y", "4", "--udid", "U"]]
    assert sim_ctl.axe_calls("hold", ["5", "6", "1.5"], "U") == [["tap", "-x", "5", "-y", "6", "--hold", "1.5", "--udid", "U"]]


def test_label_value_text_and_reads():
    assert sim_ctl.axe_calls("tap-label", ["Log In"], "U") == [["tap", "--label", "Log In", "--udid", "U"]]
    assert sim_ctl.axe_calls("tap-value", ["Search"], "U") == [["tap", "--value", "Search", "--udid", "U"]]
    assert sim_ctl.axe_calls("type", ["hi; rm -rf /"], "U") == [["type", "hi; rm -rf /", "--udid", "U"]]
    assert sim_ctl.axe_calls("ui", [], "U") == [["describe-ui", "--udid", "U"]]


def test_keys_and_clear():
    assert sim_ctl.axe_calls("key", ["return"], "U") == [["key", "40", "--udid", "U"]]
    assert sim_ctl.axe_calls("key", ["clear"], "U") == [
        ["key-combo", "--modifiers", "227", "--key", "4", "--udid", "U"], ["key", "42", "--udid", "U"]]


def test_values_are_checked():
    assert sim_ctl.valid("tap", ["1", "2"])
    assert not sim_ctl.valid("tap", ["1", "-2"])
    assert not sim_ctl.valid("key", ["f5"])
    assert not sim_ctl.valid("launch", ["-com.x"])
    assert not sim_ctl.valid("type", ["-x"])
    assert not sim_ctl.valid("erase", [])


def test_simctl_actions():
    assert sim_ctl.simctl_calls("terminate", ["com.x.app"], "U") == [["xcrun", "simctl", "terminate", "U", "com.x.app"]]
    assert sim_ctl.simctl_calls("reboot", [], "U") == [
        ["xcrun", "simctl", "shutdown", "U"], ["xcrun", "simctl", "boot", "U"], ["xcrun", "simctl", "bootstatus", "U", "-b"]]
    assert sim_ctl.parse_steps("terminate com.x.app; reboot; launch com.x.app") == [
        ("terminate", ["com.x.app"]), ("reboot", []), ("launch", ["com.x.app"])]


def test_steps_parse_and_refuse():
    assert sim_ctl.parse_steps("tap 47 353; key clear; type 10 ft; tap-label Log In") == [
        ("tap", ["47", "353"]), ("key", ["clear"]), ("type", ["10 ft"]), ("tap-label", ["Log In"])]
    assert sim_ctl.parse_steps("tap 1") is None
    assert sim_ctl.parse_steps("ui") is None
    assert sim_ctl.parse_steps("pick iPhone 17") is None
    assert sim_ctl.parse_steps("key f5") is None
    assert sim_ctl.parse_steps(";".join(["key return"] * 21)) is None
    assert sim_ctl.parse_steps(" ; ") is None


def test_ui_lines_flatten_the_tree():
    raw = ('[{"type": "Application", "AXLabel": "Settings", "frame": {"x": 0, "y": 0, "width": 402, "height": 874},'
           ' "children": [{"type": "Button", "AXLabel": "General", "frame": {"x": 16, "y": 300.4, "width": 370, "height": 52}},'
           ' {"type": "Group", "AXLabel": null, "children": []}]}]')
    assert sim_ctl.ui_lines(raw) == ["Settings · Application · 0,0 402×874", "General · Button · 16,300 370×52"]


def test_bad_usage():
    assert sim_ctl.main([]) == 2
    assert sim_ctl.main(["tap", "1"]) == 2
    assert sim_ctl.main(["steps", "ui"]) == 2
