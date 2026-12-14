"""A tiny API description in the format of pixera_api.json (written for the tests, not copied)."""

from __future__ import annotations

import json
from pathlib import Path


def _ret(type_name: str) -> list[dict[str, str]]:
    return [{"name": type_name, "type": type_name}]


SPEC = {
    "name": "Pixera",
    "namespaces": [
        {
            "name": "Utility",
            "functions": [
                {"name": "getApiRevision", "params": [], "returnValues": _ret("int"),
                 "documentation": "Returns the current revision of the API.\r\nSecond line.\r\n"},
            ],
        },
        {
            "name": "Timelines",
            "functions": [
                {"name": "getTimelineFromName", "deliver": "Pixera.Timelines.Timeline",
                 "params": [{"name": "name", "type": "string"}], "returnValues": _ret("handle"),
                 "documentation": "Returns the handle of the timeline with the given name."},
            ],
            "classes": [
                {
                    "name": "Timeline",
                    "methods": [
                        {"name": "play", "params": [], "returnValues": _ret("null"),
                         "documentation": "Starts playback."},
                        {"name": "setOpacity", "params": [{"name": "value", "type": "double"}],
                         "returnValues": _ret("null")},
                        {"name": "getInst", "deliver": "Pixera.Timelines.Timeline",
                         "params": [{"name": "instancePath", "type": "string"}], "returnValues": _ret("handle")},
                    ],
                }
            ],
            "structs": [{"name": "TimelineAttributes", "params": [{"name": "index", "type": "int"}]}],
        },
        {
            "name": "Compound",
            "functions": [
                {"name": "applyCueOnTimeline",
                 "params": [{"name": "timelineName", "type": "string"}, {"name": "cueName", "type": "string"},
                            {"name": "blendDuration", "type": "optional<double>"}],
                 "returnValues": _ret("null")},
                {"name": "setTransportModeOnTimeline",
                 "params": [{"name": "timelineName", "type": "string"}, {"name": "mode", "type": "int"}],
                 "returnValues": _ret("null")},
            ],
        },
        {
            "name": "Session",
            "functions": [{"name": "saveProject", "params": [], "returnValues": _ret("null")}],
        },
        {
            "name": "Settings",
            "namespaces": [
                {"name": "SettingsGeneral",
                 "functions": [{"name": "getFadeToTimeDuration", "params": [], "returnValues": _ret("int")}]},
            ],
        },
    ],
}


def write_install(root: Path, revision: int = 513) -> Path:
    """Lay out <root>/data/api/pixera_api.json (with BOM, as Pixera writes it) plus the docs file."""
    api = root / "data" / "api"
    (api / "docs").mkdir(parents=True)
    (api / "pixera_api.json").write_text(json.dumps(SPEC), encoding="utf-8-sig")
    (api / "docs" / f"pixera_api_plain_rev{revision}.txt").write_text("", encoding="utf-8")
    return api / "pixera_api.json"
