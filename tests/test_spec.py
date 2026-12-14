from __future__ import annotations

import pytest

from fixtures import write_install
from pixera_mcp.spec import ApiSpec, SpecLocation, choose_spec, locate_specs


@pytest.fixture
def spec(tmp_path) -> ApiSpec:
    write_install(tmp_path)
    locations = locate_specs(str(tmp_path))
    return ApiSpec.load(locations[0])


def test_locate_reads_revision_from_docs(tmp_path):
    path = write_install(tmp_path, revision=513)
    assert locate_specs(str(tmp_path)) == [SpecLocation(path, 513)]
    assert locate_specs(str(path)) == [SpecLocation(path, 513)]
    assert locate_specs(str(tmp_path / "missing")) == []


def test_choose_prefers_matching_revision(tmp_path):
    a, b = SpecLocation(tmp_path / "a", 511), SpecLocation(tmp_path / "b", 513)
    assert choose_spec([a, b], 513) == b
    assert choose_spec([a, b], None) == a
    assert choose_spec([], 513) is None


def test_index_covers_functions_classes_and_nested_namespaces(spec):
    assert "Pixera.Utility.getApiRevision" in spec.methods
    assert "Pixera.Timelines.Timeline.play" in spec.methods
    assert "Pixera.Settings.SettingsGeneral.getFadeToTimeDuration" in spec.methods
    assert spec.classes["Pixera.Timelines.Timeline"][0] == "Pixera.Timelines.Timeline.play"
    assert spec.structs["TimelineAttributes"][0].name == "index"
    assert spec.methods["Pixera.Utility.getApiRevision"].doc == "Returns the current revision of the API.\nSecond line."


def test_signature_shows_handle_and_delivered_class(spec):
    assert spec.methods["Pixera.Timelines.Timeline.setOpacity"].signature() == (
        "null Pixera.Timelines.Timeline.setOpacity(handle handle, double value)"
    )
    assert spec.methods["Pixera.Timelines.getTimelineFromName"].signature() == (
        "handle -> Pixera.Timelines.Timeline Pixera.Timelines.getTimelineFromName(string name)"
    )
    assert not spec.methods["Pixera.Timelines.Timeline.getInst"].needs_handle


def test_search_ranks_name_hits_and_requires_all_terms(spec):
    assert spec.search("opacity")[0].name == "Pixera.Timelines.Timeline.setOpacity"
    assert spec.search("timeline name")[0].name == "Pixera.Timelines.getTimelineFromName"
    assert [m.name for m in spec.search("revision")] == ["Pixera.Utility.getApiRevision"]
    assert spec.search("opacity nonsense") == []
    assert spec.search("  ") == []


def test_validate_accepts_correct_calls(spec):
    assert spec.validate("Pixera.Timelines.Timeline.setOpacity", {"handle": 123, "value": 0.5}) == []
    assert spec.validate("Pixera.Timelines.Timeline.setOpacity", {"handle": 123.0, "value": 1}) == []
    assert spec.validate("Pixera.Timelines.Timeline.getInst", {"instancePath": "Timeline 1"}) == []
    assert spec.validate("Pixera.Compound.applyCueOnTimeline", {"timelineName": "T", "cueName": "C"}) == []


def test_validate_explains_missing_handle(spec):
    errors = spec.validate("Pixera.Timelines.Timeline.play", {})
    assert len(errors) == 1
    assert "needs 'handle'" in errors[0]
    assert "Pixera.Timelines.getTimelineFromName" in errors[0]


def test_validate_reports_parameter_problems(spec):
    errors = spec.validate("Pixera.Compound.setTransportModeOnTimeline", {"timeline": "T", "mode": True})
    assert any("Unknown parameter 'timeline'" in e for e in errors)
    assert any("'mode' must be int" in e for e in errors)
    assert any("Missing parameter 'timelineName'" in e for e in errors)
    assert spec.validate("Pixera.Timelines.Timeline.setOpacity", {"handle": "x", "value": 1}) == [
        "'handle' must be an integer, got 'x'."
    ]


def test_validate_suggests_close_names(spec):
    errors = spec.validate("Pixera.Timelines.Timeline.plays", {})
    assert errors[0].startswith("Unknown method")
    assert "Pixera.Timelines.Timeline.play" in errors[0]
