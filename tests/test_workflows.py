from __future__ import annotations

import json
from typing import Any

import pytest
from mcp.server.mcpserver.exceptions import ToolError

from pixera_mcp.spec import ApiSpec, locate_specs
from pixera_mcp.workflows import Workflows

TREE = {
    "name": "Root",
    "children": [
        {"kind": "folder", "name": "Media", "children": [
            {"kind": "folder", "name": "Test Patterns", "children": [
                {"kind": "resource", "name": "LED_Wall (2700x830)", "type": "Image", "handle": 11, "duration": 0.0,
                 "thumb": "iVBOR" + "A" * 3000},
            ]},
            {"kind": "resource", "name": "wall.mp4", "type": "Video", "handle": 12, "duration": 136.8},
            {"kind": "folder", "name": "Empty", "children": []},
        ]},
    ],
}

LAYER_DESC = {
    "Media": "Media/wall.mp4", "Opacity": 0.5, "Opacity_max": 1.0, "Opacity_min": 0.0, "Volume": 1.0, "mute": False,
    "Position": {"X": 1.0, "X_max": 40.0, "Y": 2.0, "Z": 3.0},
    "Rotation": {"X": 0.0, "Y": 90.0, "Z": 0.0},
    "Size": {"D": 0.0, "H": 830.0, "W": 2700.0},
}


class FakeApi:
    """Answers like Pixera for the Expo-like test project; records every call."""

    def __init__(self, **overrides: Any) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.responses: dict[str, Any] = {
            "Pixera.Session.getProjectName": "Expo",
            "Pixera.Resources.getJsonDescrip": json.dumps(TREE),
            "Pixera.Resources.getResourceFolderWithNamePath": lambda p: {"Media": 1, "Media/Test Patterns": 2}.get(p["namePath"], 0),
            "Pixera.Resources.ResourceFolder.getResourceByName": lambda p: {
                (1, "wall.mp4"): 12, (2, "LED_Wall (2700x830)"): 11}.get((p["handle"], p["name"]), 0),
            "Pixera.Resources.Resource.getFilePath": r"C:\media\wall.mp4",
            "Pixera.Resources.Resource.getResolution": [2700.0, 830.0],
            "Pixera.Resources.Resource.getName": "new.png",
            "Pixera.Timelines.getTimelines": [100],
            "Pixera.Timelines.getTimelineNames": ["WALL"],
            "Pixera.Timelines.getTimelineFromName": lambda p: 100 if p["name"] == "WALL" else 0,
            "Pixera.Timelines.Timeline.getTimelineInfosAsJsonString": json.dumps(
                {"Mode": "Pause", "fps": 60.0, "name": "WALL", "opacity": 1.0, "time": "00:00:11:36"}),
            "Pixera.Timelines.Timeline.getLayerNames": ["Wall"],
            "Pixera.Timelines.Timeline.getLayers": [200],
            "Pixera.Timelines.Timeline.getCueInfosAsJsonString": "null",
            "Pixera.Timelines.Timeline.getCueFromNumber": lambda p: 300 if p["number"] == 3 else 0,
            "Pixera.Timelines.Timeline.getCueFromName": lambda p: 301 if p["name"] == "Intro" else 0,
            "Pixera.Timelines.Timeline.getCueNames": ["Intro"],
            "Pixera.Timelines.Timeline.getName": "WALL",
            "Pixera.Timelines.Timeline.getFps": 60.0,
            "Pixera.Timelines.Cue.getName": "Intro",
            "Pixera.Timelines.Layer.getInst": lambda p: 200 if p["instancePath"] == "WALL.Wall" else 0,
            "Pixera.Timelines.Layer.getInstancePath": "WALL.Wall",
            "Pixera.Timelines.Layer.getLayerJsonDescrip": json.dumps(LAYER_DESC),
            "Pixera.Timelines.Layer.getJsonDescrip": json.dumps(
                {"children": [{"duration": 8208.0, "resourceHandle": 12, "time": 120.0}]}),
            "Pixera.Timelines.Layer.getScreenGroupPresenceNames": ["WALL"],
            "Pixera.Timelines.Layer.getNodeWithName": 400,
            "Pixera.Compound.getTransportModeOnTimeline": 2,
            "Pixera.Compound.getCurrentHMSFOfTimeline": "00:00:05:00",
            "Pixera.Compound.getResourceAssignedToLayer": "Media/wall.mp4",
            "Pixera.Compound.addResourceToFolder": 13,
            "Pixera.Screens.getScreens": [500],
            "Pixera.Screens.getScreenNames": ["LED_Wall"],
            "Pixera.Screens.getScreenWithName": lambda p: 500 if p["name"] == "LED_Wall" else 0,
            "Pixera.Screens.Screen.getName": "LED_Wall",
            "Pixera.Screens.Screen.getPosition": {"x": 0.0, "y": 0.0, "z": 0.0},
            "Pixera.Screens.Screen.getRotation": {"x": 0.0, "y": 0.0, "z": 0.0},
            "Pixera.Screens.Screen.getScale": {"x": 1.0, "y": 1.0, "z": 1.0},
            "Pixera.Screens.Screen.getSize": {"x": 8.0, "y": 2.8, "z": 5.5},
            "Pixera.Screens.Screen.getContentResolution": [2700, 830],
            "Pixera.Screens.Screen.getIsVisible": True,
            "Pixera.Screens.Screen.getOutput": [600],
            "Pixera.Screens.addScreenFromFile": 700,
            "Pixera.LiveSystems.Output.getName": "Output 1",
            "Pixera.LiveSystems.getLiveSystems": [800],
            "Pixera.LiveSystems.LiveSystem.getGraphicsDevices": [810],
            "Pixera.LiveSystems.GraphicsDevice.getAllOutputs": [600, 601],
            "Pixera.LiveSystems.Output.getAssignedScreens": lambda p: [500] if p["handle"] == 600 else [],
            "Pixera.LiveSystems.LiveSystem.getStructureJson": json.dumps({
                "name": "Local", "ip": "127.0.0.1", "state": "Engine Opened",
                "graphicsDevices": [{"name": "Graphics Card 1", "type": "RTX", "outputs": [
                    {"name": "Output 1", "enabled": True, "active": True, "fps": 60.0, "resolution": [3840, 2160]},
                    {"name": "Output 2 (Disabled)", "enabled": False, "resolution": [640, 480]}]}],
                "videoDevices": [{"name": "Art-Net", "streams": [
                    {"type": "Output", "name": "Art-Net Out", "resolution": [1920, 1080], "fps": 44.0, "active": False},
                    {"type": "Input", "name": "Cam"}]}],
            }),
            "Pixera.Utility.pollMonitoring": 1,
            **overrides,
        }

    def __call__(self, method: str, params: dict[str, Any]) -> Any:
        self.calls.append((method, dict(params)))
        response = self.responses.get(method)
        return response(params) if callable(response) else response

    def sent(self, method: str) -> list[dict[str, Any]]:
        return [p for m, p in self.calls if m == method]


@pytest.fixture
def api() -> FakeApi:
    return FakeApi()


@pytest.fixture
def wf(api) -> Workflows:
    return Workflows(api)


def test_overview(wf):
    info = json.loads(wf.overview())
    assert info["project"] == "Expo"
    assert info["timelines"][0] == {"name": "WALL", "mode": "pause", "time": "00:00:11:36", "fps": 60.0,
                                    "opacity": 1.0, "layers": ["Wall"]}
    assert info["screens"][0]["sizeM"] == [8.0, 2.8, 5.5]
    assert info["resources"] == {"Image": 1, "Video": 1}


def test_resources_lists_paths_and_filters(wf):
    text = wf.resources()
    assert "Media/Test Patterns/LED_Wall (2700x830)  [Image]" in text
    assert "Media/wall.mp4  [Video] 136.80s" in text
    assert "Media/Empty/  (empty folder)" in text
    assert "iVBOR" not in text
    only = wf.resources("Media/Test Patterns", details=True)
    assert "Media/wall.mp4" not in only
    assert "2700x830  file=C:\\media\\wall.mp4" in only
    with pytest.raises(ToolError, match="Top folders: \\['Media'\\]"):
        wf.resources("Medi")


def test_resource_lookup(wf):
    assert wf.resource_handle("Media/Test Patterns/LED_Wall (2700x830)") == 11
    with pytest.raises(ToolError, match="In Media/Test Patterns"):
        wf.resource_handle("Media/Test Patterns/LED_Wall")
    with pytest.raises(ToolError, match="pixera_resources"):
        wf.resource_handle("Nope/x.png")


def test_timeline_converts_frames_and_names_resources(wf):
    info = json.loads(wf.timeline("WALL"))
    layer = info["layers"][0]
    assert layer["clips"] == [{"start_s": 2.0, "duration_s": 136.8, "resource": "Media/wall.mp4"}]
    assert layer["position"] == [1.0, 2.0, 3.0]
    assert layer["size"] == [2700.0, 830.0, 0.0]
    assert layer["opacity"] == 0.5
    assert info["cues"] == []
    with pytest.raises(ToolError, match="Timelines: \\['WALL'\\]"):
        wf.timeline("Wall")


def test_layer_lookup_lists_layers(wf):
    with pytest.raises(ToolError, match="Layers of WALL: WALL.Wall"):
        wf.layer_handle("WALL.Wal")


def test_screens_and_outputs(wf):
    screen = json.loads(wf.screens())[0]
    assert screen["outputs"] == ["Output 1"]
    system = json.loads(wf.outputs())[0]
    card = system["graphicsDevices"][0]
    assert card["outputs"] == [{"name": "Output 1", "resolution": [3840, 2160], "fps": 60.0, "active": True,
                                "screens": ["LED_Wall"]}]
    assert card["disabledOutputs"] == 1
    assert system["streamOutputs"] == [{"device": "Art-Net", "name": "Art-Net Out", "resolution": [1920, 1080],
                                        "fps": 44.0, "active": False}]


def test_events(api, wf):
    assert wf.events() == "No changes since the last poll."
    api.responses["Pixera.Utility.pollMonitoring"] = [
        {"name": "timelineTransport", "entries": [{"handle": 100, "value": 1}]},
        {"name": "timelinePositions", "entries": [{"handle": 100, "value": 450}]},
        {"name": "cueApplied", "entries": [{"handles": [301]}]},
        {"name": "clipAdded", "entries": []},
    ]
    assert json.loads(wf.events()) == [
        {"subject": "timelineTransport", "entries": [{"object": "WALL", "value": "play"}]},
        {"subject": "timelinePositions", "entries": [{"object": "WALL", "value": 450, "seconds": 7.5}]},
        {"subject": "cueApplied", "entries": [{"objects": ["Intro"]}]},
    ]


def test_transport(api, wf):
    assert json.loads(wf.transport("WALL", "play")) == {"timeline": "WALL", "mode": "pause", "time": "00:00:05:00"}
    assert api.sent("Pixera.Compound.setTransportModeOnTimeline") == [{"timelineName": "WALL", "mode": 1}]
    wf.transport("WALL", "pause", 5)
    assert api.sent("Pixera.Compound.setCurrentTimeAndTransportModeOfTimelineInSeconds") == [
        {"name": "WALL", "time": 5.0, "mode": 2}]
    wf.transport("WALL", "seek", 1.5)
    assert api.sent("Pixera.Compound.setCurrentTimeOfTimelineInSeconds") == [{"name": "WALL", "time": 1.5}]
    with pytest.raises(ToolError, match="seek needs seconds"):
        wf.transport("WALL", "seek")
    with pytest.raises(ToolError, match="action must be"):
        wf.transport("WALL", "jump")
    with pytest.raises(ToolError, match="No timeline"):
        wf.transport("X", "play")


def test_apply_cue(api, wf):
    wf.apply_cue("WALL", "3", 2)
    assert api.sent("Pixera.Compound.applyCueNumberOnTimeline") == [
        {"timelineName": "WALL", "blendDuration": 2.0, "cueNumber": 3}]
    wf.apply_cue("WALL", "Intro")
    assert api.sent("Pixera.Compound.applyCueOnTimeline") == [{"timelineName": "WALL", "cueName": "Intro"}]
    with pytest.raises(ToolError, match="Cues: \\['Intro'\\]"):
        wf.apply_cue("WALL", "Outro")


def test_assign_resource_checks_both_paths(api, wf):
    assert json.loads(wf.assign_resource("WALL.Wall", "Media/wall.mp4"))["resource"] == "Media/wall.mp4"
    assert api.sent("Pixera.Compound.assignResourceToLayer") == [
        {"resourcePath": "Media/wall.mp4", "layerPath": "WALL.Wall"}]
    with pytest.raises(ToolError, match="No resource"):
        wf.assign_resource("WALL.Wall", "Media/missing.mp4")
    assert len(api.sent("Pixera.Compound.assignResourceToLayer")) == 1


def test_set_layer(api, wf):
    wf.set_layer("WALL.Wall", opacity=0.25, fade_ms=500, muted=True, size=[2700, 830, 0])
    assert api.sent("Pixera.Timelines.Layer.setOpacity") == [{"handle": 200, "value": 0.25, "fadeTimeMs": 500}]
    assert api.sent("Pixera.Timelines.Layer.muteLayer") == [{"handle": 200}]
    assert api.sent("Pixera.Timelines.Layer.getNodeWithName") == [{"handle": 200, "name": "Size"}]
    assert api.sent("Pixera.Timelines.Node.setValues") == [{"handle": 400, "values": [2700.0, 830.0, 0.0]}]
    with pytest.raises(ToolError, match="three values"):
        wf.set_layer("WALL.Wall", rotation=[0, 90])


def test_set_screen(api, wf):
    wf.set_screen("LED_Wall", position=[1, 2, 3], rotation=[0, 90, 0], content_resolution=[2700, 830], visible=False)
    assert api.sent("Pixera.Screens.Screen.setPosition") == [{"handle": 500, "xPos": 1.0, "yPos": 2.0, "zPos": 3.0}]
    assert api.sent("Pixera.Screens.Screen.setRotation") == [{"handle": 500, "xRot": 0.0, "yRot": 90.0, "zRot": 0.0}]
    assert api.sent("Pixera.Screens.Screen.setContentResolution") == [{"handle": 500, "width": 2700, "height": 830}]
    assert api.sent("Pixera.Screens.Screen.setIsVisible") == [{"handle": 500, "isVisible": False}]


def test_import_model(api, wf):
    info = json.loads(wf.import_model(r"C:\m\room.obj", name="Room", position=[0, 0, 1]))
    assert info["handle"] == 700
    assert api.sent("Pixera.Screens.addScreenFromFile") == [{
        "filePath": r"C:\m\room.obj", "isActiveScreen": True, "preserveMeshes": False, "name": "Room",
        "xPos": 0.0, "yPos": 0.0, "zPos": 1.0}]
    api.responses["Pixera.Screens.addScreenFromFile"] = 0
    with pytest.raises(ToolError, match="did not import"):
        wf.import_model(r"C:\m\missing.obj")


def test_add_relink_refresh(api, wf):
    assert json.loads(wf.add_resource(r"C:\m\new.png"))["resource"] == "Media/new.png"
    with pytest.raises(ToolError, match="No resource folder"):
        wf.add_resource(r"C:\m\new.png", "Nope")
    relinked = json.loads(wf.relink_resource("Media/wall.mp4", r"C:\other\wall.mp4"))
    assert "warning" in relinked
    assert wf.refresh("Media/Test Patterns") == "Refreshed all resources in Media/Test Patterns."
    assert api.sent("Pixera.Resources.ResourceFolder.refreshResources") == [{"handle": 2}]
    assert wf.refresh("Media/wall.mp4") == "Refreshed Media/wall.mp4."
    assert api.sent("Pixera.Compound.refreshResource") == [{"resourcePath": "Media/wall.mp4"}]


def test_every_call_matches_the_installed_api():
    """Guards method and parameter names against the real pixera_api.json, where installed."""
    locations = locate_specs()
    if not locations:
        pytest.skip("no PIXERA installation with pixera_api.json")
    spec = ApiSpec.load(locations[0])
    api = FakeApi(**{"Pixera.Utility.pollMonitoring": [
        {"name": "timelinePositions", "entries": [{"handle": 100, "value": 450}]},
        {"name": "cueApplied", "entries": [{"handles": [301]}]},
    ]})
    wf = Workflows(api)
    wf.overview()
    wf.resources(details=True)
    wf.timeline("WALL")
    wf.screens()
    wf.outputs()
    wf.events()
    for action, seconds in (("play", None), ("pause", 1.0), ("seek", 2.0), ("toggle", None)):
        wf.transport("WALL", action, seconds)
    wf.apply_cue("WALL", "3", 1.0)
    wf.apply_cue("WALL", "Intro")
    wf.assign_resource("WALL.Wall", "Media/wall.mp4")
    wf.set_layer("WALL.Wall", opacity=1, volume=1, muted=False, fade_ms=10, position=[0, 0, 0], rotation=[0, 0, 0],
                 size=[1, 1, 0])
    wf.set_screen("LED_Wall", position=[0, 0, 0], rotation=[0, 0, 0], scale=[1, 1, 1], size=[1, 1, 1],
                  content_resolution=[1, 1], visible=True)
    wf.add_resource(r"C:\m\new.png")
    wf.relink_resource("Media/wall.mp4", r"C:\m\wall.mp4")
    wf.refresh("Media/Test Patterns")
    wf.refresh("Media/wall.mp4")
    wf.import_model(r"C:\m\room.obj", name="Room", position=[0, 0, 0])
    problems = {m: spec.validate(m, p) for m, p in api.calls if spec.validate(m, p)}
    assert problems == {}
