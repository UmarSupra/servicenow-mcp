"""Incident tool helpers."""

from __future__ import annotations

from servicenow_mcp.tools.incidents import _state_to_value, _looks_like_sys_id


def test_state_name_translation():
    assert _state_to_value("new") == "1"
    assert _state_to_value("In Progress") == "2"
    assert _state_to_value("ON_HOLD") == "3"
    assert _state_to_value("resolved") == "6"
    assert _state_to_value("cancelled") == "8"
    assert _state_to_value("canceled") == "8"


def test_state_passthrough_for_unknown():
    assert _state_to_value("7") == "7"
    assert _state_to_value("custom_state") == "custom_state"


def test_looks_like_sys_id():
    assert _looks_like_sys_id("0123456789abcdef0123456789abcdef")
    assert not _looks_like_sys_id("short")
    assert not _looks_like_sys_id("0123456789abcdef0123456789abcdez")  # z
    assert not _looks_like_sys_id("INC0012345")
