from __future__ import annotations

import json

import pytest

from pixera_mcp.safety import classify
from pixera_mcp.trim import compact, render


@pytest.mark.parametrize(
    ("method", "level"),
    [
        ("Pixera.Utility.getApiRevision", "read"),
        ("Pixera.Timelines.Cue.isActive", "read"),
        ("Pixera.Utility.noop", "read"),
        ("Pixera.Timelines.Timeline.play", "write"),
        ("Pixera.Resources.Resource.replace", "write"),
        ("Pixera.Compound.refreshResource", "write"),
        ("Pixera.Session.saveProject", "critical"),
        ("Pixera.Session.loadProject", "critical"),
        ("Pixera.Utility.runJsScript", "critical"),
        ("Pixera.Utility.readFileString", "critical"),
        ("Pixera.Timelines.Layer.removeThis", "critical"),
        ("Pixera.Session.shutdownSystem", "critical"),
        ("Pixera.LiveSystems.LiveSystem.shutDown", "critical"),
    ],
)
def test_classify(method, level):
    assert classify(method) == level


def test_compact_drops_base64_and_parses_json_strings():
    thumb = "iVBORw0KGgo" + "A" * 5000
    nested = json.dumps({"name": "Media", "children": [{"name": "a.png", "thumb": thumb}]})
    result = compact(nested)
    assert result["children"][0]["name"] == "a.png"
    assert result["children"][0]["thumb"] == f"<base64 data, {len(thumb)} chars omitted>"


def test_compact_keeps_normal_text():
    text = "C:\\Media\\file with spaces.png"
    assert compact(text) == text
    assert compact("{not json") == "{not json"


def test_render_truncates_with_note():
    text = render(list(range(5000)), max_chars=100)
    assert text.startswith("[0, 1, 2")
    assert "truncated" in text
