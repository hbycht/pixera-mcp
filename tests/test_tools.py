from __future__ import annotations

import json
from collections import deque

import pytest
from mcp.server.mcpserver.exceptions import ToolError

from fixtures import write_install
from pixera_mcp.client import PixeraError
from pixera_mcp.server import PixeraTools


class StubClient:
    address = "stub:1400"

    def __init__(self, results: dict | None = None) -> None:
        self.results = {"Pixera.Utility.getApiRevision": 513, **(results or {})}
        self.calls: list[tuple[str, dict]] = []
        self.events: deque = deque()

    def call(self, method, params=None):
        self.calls.append((method, params or {}))
        result = self.results.get(method)
        if isinstance(result, Exception):
            raise result
        return result


@pytest.fixture
def tools(tmp_path):
    write_install(tmp_path)
    return PixeraTools(StubClient({"Pixera.Timelines.getTimelineFromName": 42}), str(tmp_path))


def sent(tools) -> list[str]:
    return [m for m, _ in tools.client.calls if m != "Pixera.Utility.getApiRevision"]


def test_query_runs_read_methods(tools):
    assert tools.invoke("read", "Pixera.Timelines.getTimelineFromName", {"name": "WALL"}, 1000) == "42"


def test_query_refuses_writes(tools):
    with pytest.raises(ToolError, match="Use pixera_call"):
        tools.invoke("read", "Pixera.Timelines.Timeline.play", {"handle": 1}, 1000)
    assert sent(tools) == []


def test_call_refuses_critical_and_critical_refuses_the_rest(tools):
    with pytest.raises(ToolError, match="pixera_call_critical"):
        tools.invoke("write", "Pixera.Session.saveProject", {}, 1000)
    with pytest.raises(ToolError, match="not critical"):
        tools.invoke("critical", "Pixera.Timelines.Timeline.play", {"handle": 1}, 1000)
    assert tools.invoke("critical", "Pixera.Session.saveProject", {}, 1000) == "OK (no return value)"


def test_invalid_call_is_not_sent(tools):
    with pytest.raises(ToolError, match="Not sent to Pixera") as info:
        tools.invoke("write", "Pixera.Timelines.Timeline.play", {}, 1000)
    assert "getTimelineFromName" in str(info.value)
    assert sent(tools) == []


def test_params_may_come_as_json_text(tools):
    assert tools.invoke("read", "Pixera.Timelines.getTimelineFromName", '{"name": "WALL"}', 1000) == "42"
    with pytest.raises(ToolError, match="no valid JSON"):
        tools.invoke("read", "Pixera.Timelines.getTimelineFromName", "{name", 1000)


def test_pixera_errors_become_tool_errors(tools):
    tools.client.results["Pixera.Timelines.Timeline.play"] = PixeraError("Pixera error -32602: boom")
    with pytest.raises(ToolError, match="boom"):
        tools.invoke("write", "Pixera.Timelines.Timeline.play", {"handle": 1}, 1000)


def test_search_and_describe(tools):
    assert "[write] null Pixera.Timelines.Timeline.play(handle handle)" in tools.search("play")
    text = tools.describe("Pixera.Timelines.Timeline")
    assert text.startswith("class Pixera.Timelines.Timeline: 3 methods")
    assert "Handles come from: Pixera.Timelines.getTimelineFromName" in text
    detail = tools.describe("Pixera.Compound.applyCueOnTimeline")
    assert 'example params: {"timelineName": "", "cueName": ""}' in detail
    assert "classes: Pixera.Timelines.Timeline" in tools.describe("Pixera.Timelines")
    with pytest.raises(ToolError, match="no method"):
        tools.describe("Pixera.Nothing")


def test_status_reports_revision_and_description(tools):
    info = json.loads(tools.status())
    assert info["reachable"] is True
    assert info["apiRevision"] == 513
    assert info["apiDescription"]["revision"] == 513
    assert "warning" not in info


def test_status_warns_on_revision_mismatch(tmp_path):
    write_install(tmp_path, revision=511)
    tools = PixeraTools(StubClient(), str(tmp_path))
    assert "revision 511" in json.loads(tools.status())["warning"]


def test_calls_without_description_are_sent_unchecked(tmp_path):
    tools = PixeraTools(StubClient({"Pixera.X.y": 1}), str(tmp_path / "none"))
    assert tools.invoke("write", "Pixera.X.y", {}, 1000) == "1"
    with pytest.raises(ToolError, match="No pixera_api.json"):
        tools.search("x")
