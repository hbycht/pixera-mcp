"""Workflow tools: one call for what would otherwise take many raw API calls.

Every tool works with names and paths instead of handles, says clearly what was
not found (with the names that do exist), and reads the result back after a change.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp_types import ToolAnnotations

from .trim import compact, render

Call = Callable[[str, dict[str, Any]], Any]

MODES = {"play": 1, "pause": 2, "stop": 3}
MODE_NAMES = {v: k for k, v in MODES.items()}

T = "Pixera.Timelines."
R = "Pixera.Resources."
S = "Pixera.Screens."


def _json(value: Any) -> Any:
    """Pixera returns many structures as JSON text; "null" means nothing."""
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return value
    return compact(value)


def _plain(values: Any) -> Any:
    """Drop the *_min / *_max limits from a layer parameter description."""
    if isinstance(values, dict):
        return {k: _plain(v) for k, v in values.items() if not k.endswith(("_min", "_max"))}
    return values


def _vec(value: Any, keys: str = "xyz") -> list[float] | None:
    if isinstance(value, dict):
        return [value.get(k) for k in keys]
    return value


def _three(name: str, value: list[float] | None) -> list[float] | None:
    if value is not None and len(value) != 3:
        raise ToolError(f"{name} needs three values, got {value!r}.")
    return value


class Workflows:
    def __init__(self, call: Call) -> None:
        self._call = call

    def q(self, method: str, **params: Any) -> Any:
        return self._call(method, params)

    # --- lookups --------------------------------------------------------------

    def timeline_handle(self, name: str) -> int:
        handle = self.q(T + "getTimelineFromName", name=name)
        if not handle:
            raise ToolError(f"No timeline named {name!r}. Timelines: {self.q(T + 'getTimelineNames')}")
        return handle

    def layer_handle(self, path: str) -> int:
        handle = self.q(T + "Layer.getInst", instancePath=path)
        if not handle:
            timeline = path.split(".", 1)[0]
            hint = ""
            tl = self.q(T + "getTimelineFromName", name=timeline)
            if tl:
                hint = f" Layers of {timeline}: " + ", ".join(
                    f"{timeline}.{n}" for n in self.q(T + "Timeline.getLayerNames", handle=tl)
                )
            raise ToolError(f"No layer at {path!r} (format 'Timeline.Layer', groups add a level).{hint}")
        return handle

    def screen_handle(self, name: str) -> int:
        handle = self.q(S + "getScreenWithName", name=name)
        if not handle:
            raise ToolError(f"No screen named {name!r}. Screens: {self.q(S + 'getScreenNames')}")
        return handle

    def folder_handle(self, path: str) -> int | None:
        return self.q(R + "getResourceFolderWithNamePath", namePath=path.strip("/")) or None

    def resource_handle(self, path: str) -> int:
        folder, _, name = path.strip("/").rpartition("/")
        folder_h = self.folder_handle(folder) if folder else None
        handle = self.q(R + "ResourceFolder.getResourceByName", handle=folder_h, name=name) if folder_h else None
        if not handle:
            known = [p for p, _ in self._resource_entries() if p.rpartition("/")[0] == folder] if folder_h else []
            hint = f" In {folder}: {known}" if known else " Use pixera_resources to list the paths."
            raise ToolError(f"No resource at {path!r}.{hint}")
        return handle

    def _resource_tree(self) -> dict[str, Any]:
        return _json(self.q(R + "getJsonDescrip"))

    def _resource_entries(self, tree: dict[str, Any] | None = None) -> list[tuple[str, dict[str, Any]]]:
        """(path, node) for every folder and resource, depth first."""
        out: list[tuple[str, dict[str, Any]]] = []

        def walk(node: dict[str, Any], prefix: str) -> None:
            for child in node.get("children", []):
                path = f"{prefix}/{child['name']}" if prefix else child["name"]
                out.append((path, child))
                if child.get("kind") == "folder":
                    walk(child, path)

        walk(tree if tree is not None else self._resource_tree(), "")
        return out

    # --- read tools -------------------------------------------------------------

    def overview(self) -> str:
        timelines = []
        for handle in self.q(T + "getTimelines"):
            info = _json(self.q(T + "Timeline.getTimelineInfosAsJsonString", handle=handle)) or {}
            timelines.append({
                "name": info.get("name"),
                "mode": str(info.get("Mode", "")).lower(),
                "time": info.get("time"),
                "fps": info.get("fps"),
                "opacity": info.get("opacity"),
                "layers": self.q(T + "Timeline.getLayerNames", handle=handle),
            })
        screens = []
        for handle in self.q(S + "getScreens"):
            screens.append({
                "name": self.q(S + "Screen.getName", handle=handle),
                "contentResolution": self.q(S + "Screen.getContentResolution", handle=handle),
                "sizeM": _vec(self.q(S + "Screen.getSize", handle=handle)),
            })
        counts: dict[str, int] = {}
        for _, node in self._resource_entries():
            if node.get("kind") == "resource":
                counts[node.get("type", "?")] = counts.get(node.get("type", "?"), 0) + 1
        return render({
            "project": self.q("Pixera.Session.getProjectName"),
            "timelines": timelines,
            "screens": screens,
            "resources": counts,
            "next": "pixera_timeline, pixera_resources, pixera_screens, pixera_outputs for details",
        })

    def resources(self, folder: str | None = None, details: bool = False) -> str:
        entries = self._resource_entries()
        if folder:
            folder = folder.strip("/")
            entries = [(p, n) for p, n in entries if p == folder or p.startswith(folder + "/")]
            if not entries:
                tops = sorted({p.split("/")[0] for p, _ in self._resource_entries()})
                raise ToolError(f"No folder {folder!r}. Top folders: {tops}")
        lines = []
        for path, node in entries:
            if node.get("kind") == "folder":
                if not node.get("children"):
                    lines.append(f"{path}/  (empty folder)")
                continue
            line = f"{path}  [{node.get('type')}]"
            if node.get("duration"):
                line += f" {node['duration']:.2f}s"
            if details:
                handle = node.get("handle")
                res = self.q(R + "Resource.getResolution", handle=handle)
                if res and any(res):
                    line += f" {int(res[0])}x{int(res[1])}"
                file_path = self.q(R + "Resource.getFilePath", handle=handle)
                if file_path:
                    line += f"  file={file_path}"
            lines.append(line)
        header = "Resource paths as used by pixera_assign_resource, pixera_refresh and Pixera.Compound methods:"
        return "\n".join([header, *lines]) if lines else "No resources."

    def timeline(self, name: str) -> str:
        handle = self.timeline_handle(name)
        info = _json(self.q(T + "Timeline.getTimelineInfosAsJsonString", handle=handle)) or {}
        fps = info.get("fps") or 0
        names = {n.get("handle"): p for p, n in self._resource_entries() if n.get("kind") == "resource"}
        layers = []
        for lh in self.q(T + "Timeline.getLayers", handle=handle):
            desc = _plain(_json(self.q(T + "Layer.getLayerJsonDescrip", handle=lh)) or {})
            clips = []
            for clip in (_json(self.q(T + "Layer.getJsonDescrip", handle=lh)) or {}).get("children", []):
                clips.append({
                    "start_s": round(clip.get("time", 0) / fps, 3) if fps else clip.get("time"),
                    "duration_s": round(clip.get("duration", 0) / fps, 3) if fps else clip.get("duration"),
                    "resource": names.get(clip.get("resourceHandle"), clip.get("resourceHandle")),
                })
            layers.append({
                "path": self.q(T + "Layer.getInstancePath", handle=lh),
                "media": desc.get("Media"),
                "opacity": desc.get("Opacity"),
                "volume": desc.get("Volume"),
                "muted": desc.get("mute"),
                "position": _vec(desc.get("Position"), "XYZ"),
                "rotation": _vec(desc.get("Rotation"), "XYZ"),
                "size": _vec(desc.get("Size"), "WHD"),
                "screenGroups": self.q(T + "Layer.getScreenGroupPresenceNames", handle=lh),
                "clips": clips,
            })
        cues = _json(self.q(T + "Timeline.getCueInfosAsJsonString", handle=handle))
        return render({
            "name": info.get("name"),
            "mode": str(info.get("Mode", "")).lower(),
            "time": info.get("time"),
            "fps": fps,
            "opacity": info.get("opacity"),
            "layers": layers,
            "cues": cues or [],
        })

    def screens(self) -> str:
        out = []
        for handle in self.q(S + "getScreens"):
            outputs = [self.q("Pixera.LiveSystems.Output.getName", handle=o)
                       for o in self.q(S + "Screen.getOutput", handle=handle) or []]
            out.append({
                "name": self.q(S + "Screen.getName", handle=handle),
                "position": _vec(self.q(S + "Screen.getPosition", handle=handle)),
                "rotation": _vec(self.q(S + "Screen.getRotation", handle=handle)),
                "scale": _vec(self.q(S + "Screen.getScale", handle=handle)),
                "sizeM": _vec(self.q(S + "Screen.getSize", handle=handle)),
                "contentResolution": self.q(S + "Screen.getContentResolution", handle=handle),
                "visible": self.q(S + "Screen.getIsVisible", handle=handle),
                "outputs": outputs,
            })
        return render(out)

    def outputs(self, include_disabled: bool = False) -> str:
        systems = []
        for sys_h in self.q("Pixera.LiveSystems.getLiveSystems"):
            structure = _json(self.q("Pixera.LiveSystems.LiveSystem.getStructureJson", handle=sys_h)) or {}
            device_handles = self.q("Pixera.LiveSystems.LiveSystem.getGraphicsDevices", handle=sys_h) or []
            cards = []
            for index, card in enumerate(structure.get("graphicsDevices", [])):
                handles = []
                if index < len(device_handles):
                    handles = self.q("Pixera.LiveSystems.GraphicsDevice.getAllOutputs", handle=device_handles[index]) or []
                outputs, disabled = [], 0
                for o_index, output in enumerate(card.get("outputs", [])):
                    if not output.get("enabled") and not include_disabled:
                        disabled += 1
                        continue
                    screens = []
                    if o_index < len(handles):
                        screens = [self.q(S + "Screen.getName", handle=s)
                                   for s in self.q("Pixera.LiveSystems.Output.getAssignedScreens", handle=handles[o_index]) or []]
                    outputs.append({
                        "name": output.get("name"),
                        "resolution": output.get("resolution"),
                        "fps": output.get("fps"),
                        "active": output.get("active"),
                        "screens": screens,
                    })
                cards.append({"name": card.get("name"), "type": card.get("type"), "outputs": outputs,
                              "disabledOutputs": disabled})
            streams = [
                {"device": dev.get("name"), "name": s.get("name"), "resolution": s.get("resolution"),
                 "fps": s.get("fps"), "active": s.get("active")}
                for dev in structure.get("videoDevices", [])
                for s in dev.get("streams", [])
                if s.get("type") == "Output"
            ]
            systems.append({"name": structure.get("name"), "ip": structure.get("ip"), "state": structure.get("state"),
                            "graphicsDevices": cards, "streamOutputs": streams})
        return render(systems)

    def events(self) -> str:
        """Changes since the last poll on this connection (Pixera keeps them until asked)."""
        result = self.q("Pixera.Utility.pollMonitoring")
        subjects = result if isinstance(result, list) else (result or {}).get("result") if isinstance(result, dict) else None
        if not subjects:
            return "No changes since the last poll."
        out = []
        for subject in subjects:
            name = subject.get("name", "?")
            entries = []
            for entry in subject.get("entries", []):
                handles = entry.get("handles")
                if handles is not None:
                    entries.append({"objects": [self._name_of(name, h) for h in handles]})
                else:
                    handle, value = entry.get("handle"), entry.get("value")
                    item = {"object": self._name_of(name, handle), "value": value}
                    if name == "timelineTransport":
                        item["value"] = MODE_NAMES.get(value, value)
                    elif name.startswith("timeline") and isinstance(value, (int, float)) and handle:
                        fps = self._fps(handle)
                        if fps:
                            item["seconds"] = round(value / fps, 3)  # positions and countdowns come in frames
                    if "flag" in entry:
                        item["flag"] = entry["flag"]
                    entries.append(item)
            if entries:
                out.append({"subject": name, "entries": entries})
        return render(out) if out else "No changes since the last poll."

    def _fps(self, timeline_handle: int) -> float | None:
        try:
            return self.q(T + "Timeline.getFps", handle=timeline_handle)
        except ToolError:
            return None

    def _name_of(self, subject: str, handle: Any) -> Any:
        method = (
            T + "Timeline.getName" if subject.startswith("timeline")
            else T + "Cue.getName" if subject.startswith("cue")
            else None
        )
        if method is None or not handle:
            return handle
        try:
            return self.q(method, handle=handle) or handle
        except ToolError:
            return handle  # removed objects have no name any more

    # --- write tools ------------------------------------------------------------

    def transport(self, timeline: str, action: str, seconds: float | None = None) -> str:
        self.timeline_handle(timeline)
        action = action.lower()
        if action == "toggle":
            self.q("Pixera.Compound.toggleTransport", timelineName=timeline)
        elif action == "seek":
            if seconds is None:
                raise ToolError("seek needs seconds.")
            self.q("Pixera.Compound.setCurrentTimeOfTimelineInSeconds", name=timeline, time=float(seconds))
        elif action in MODES:
            if seconds is None:
                self.q("Pixera.Compound.setTransportModeOnTimeline", timelineName=timeline, mode=MODES[action])
            else:
                self.q("Pixera.Compound.setCurrentTimeAndTransportModeOfTimelineInSeconds",
                       name=timeline, time=float(seconds), mode=MODES[action])
        else:
            raise ToolError("action must be play, pause, stop, toggle or seek.")
        return self._timeline_state(timeline)

    def _timeline_state(self, timeline: str) -> str:
        mode = self.q("Pixera.Compound.getTransportModeOnTimeline", timelineName=timeline)
        return render({
            "timeline": timeline,
            "mode": MODE_NAMES.get(mode, mode),
            "time": self.q("Pixera.Compound.getCurrentHMSFOfTimeline", name=timeline),
        })

    def apply_cue(self, timeline: str, cue: str, blend_seconds: float | None = None) -> str:
        handle = self.timeline_handle(timeline)
        cue = cue.strip()
        by_number = cue.isdigit()
        found = (self.q(T + "Timeline.getCueFromNumber", handle=handle, number=int(cue)) if by_number
                 else self.q(T + "Timeline.getCueFromName", handle=handle, name=cue))
        if not found:
            raise ToolError(f"No cue {cue!r} on {timeline}. Cues: {self.q(T + 'Timeline.getCueNames', handle=handle)}")
        params: dict[str, Any] = {"timelineName": timeline}
        if blend_seconds is not None:
            params["blendDuration"] = float(blend_seconds)
        if by_number:
            self._call("Pixera.Compound.applyCueNumberOnTimeline", {**params, "cueNumber": int(cue)})
        else:
            self._call("Pixera.Compound.applyCueOnTimeline", {**params, "cueName": cue})
        return self._timeline_state(timeline)

    def assign_resource(self, layer: str, resource: str) -> str:
        self.layer_handle(layer)
        self.resource_handle(resource)
        self.q("Pixera.Compound.assignResourceToLayer", resourcePath=resource.strip("/"), layerPath=layer)
        now = self.q("Pixera.Compound.getResourceAssignedToLayer", layerPath=layer)
        return render({"layer": layer, "resource": now})

    def set_layer(
        self,
        layer: str,
        opacity: float | None = None,
        volume: float | None = None,
        muted: bool | None = None,
        fade_ms: int | None = None,
        position: list[float] | None = None,
        rotation: list[float] | None = None,
        size: list[float] | None = None,
    ) -> str:
        handle = self.layer_handle(layer)
        fade = {"fadeTimeMs": int(fade_ms)} if fade_ms is not None else {}
        if opacity is not None:
            self._call(T + "Layer.setOpacity", {"handle": handle, "value": float(opacity), **fade})
        if volume is not None:
            self._call(T + "Layer.setVolume", {"handle": handle, "value": float(volume), **fade})
        if muted is not None:
            self.q(T + ("Layer.muteLayer" if muted else "Layer.unMuteLayer"), handle=handle)
        for node, values in (("Position", _three("position", position)), ("Rotation", _three("rotation", rotation)),
                             ("Size", _three("size", size))):
            if values is not None:
                node_h = self.q(T + "Layer.getNodeWithName", handle=handle, name=node)
                self.q(T + "Node.setValues", handle=node_h, values=[float(v) for v in values])
        desc = _plain(_json(self.q(T + "Layer.getLayerJsonDescrip", handle=handle)) or {})
        return render({
            "layer": layer,
            "opacity": desc.get("Opacity"),
            "volume": desc.get("Volume"),
            "muted": desc.get("mute"),
            "position": _vec(desc.get("Position"), "XYZ"),
            "rotation": _vec(desc.get("Rotation"), "XYZ"),
            "size": _vec(desc.get("Size"), "WHD"),
        })

    def add_resource(self, file_path: str, folder: str = "Media") -> str:
        folder = folder.strip("/")
        if not self.folder_handle(folder):
            raise ToolError(f"No resource folder {folder!r}.")
        handle = self.q("Pixera.Compound.addResourceToFolder", namePath=folder, filePath=file_path)
        if not handle:
            raise ToolError(f"Pixera did not add {file_path!r} (missing file or unsupported type?).")
        name = self.q(R + "Resource.getName", handle=handle)
        return render({"resource": f"{folder}/{name}", "file": self.q(R + "Resource.getFilePath", handle=handle)})

    def relink_resource(self, resource: str, file_path: str) -> str:
        handle = self.resource_handle(resource)
        before = self.q(R + "Resource.getFilePath", handle=handle)
        self.q(R + "Resource.replace", handle=handle, path=file_path)
        after = self.q(R + "Resource.getFilePath", handle=handle)
        result = {"resource": resource, "before": before, "after": after}
        if after == before and before != file_path:
            result["warning"] = "The file path did not change. Does the file exist on the Pixera machine?"
        return render(result)

    def refresh(self, path: str) -> str:
        path = path.strip("/")
        folder = self.folder_handle(path)
        if folder:
            self.q(R + "ResourceFolder.refreshResources", handle=folder)
            return f"Refreshed all resources in {path}."
        self.resource_handle(path)
        self.q("Pixera.Compound.refreshResource", resourcePath=path)
        return f"Refreshed {path}."

    def set_screen(
        self,
        screen: str,
        position: list[float] | None = None,
        rotation: list[float] | None = None,
        scale: list[float] | None = None,
        size: list[float] | None = None,
        content_resolution: list[int] | None = None,
        visible: bool | None = None,
    ) -> str:
        handle = self.screen_handle(screen)
        for setter, suffix, values in (
            ("setPosition", "Pos", _three("position", position)),
            ("setRotation", "Rot", _three("rotation", rotation)),
            ("setScale", "Scale", _three("scale", scale)),
            ("setSize", "Size", _three("size", size)),
        ):
            if values is not None:
                params = {f"{axis}{suffix}": float(v) for axis, v in zip("xyz", values)}
                self._call(S + "Screen." + setter, {"handle": handle, **params})
        if content_resolution is not None:
            if len(content_resolution) != 2:
                raise ToolError("content_resolution needs [width, height].")
            self.q(S + "Screen.setContentResolution", handle=handle,
                   width=int(content_resolution[0]), height=int(content_resolution[1]))
        if visible is not None:
            self.q(S + "Screen.setIsVisible", handle=handle, isVisible=bool(visible))
        return render({
            "screen": screen,
            "position": _vec(self.q(S + "Screen.getPosition", handle=handle)),
            "rotation": _vec(self.q(S + "Screen.getRotation", handle=handle)),
            "scale": _vec(self.q(S + "Screen.getScale", handle=handle)),
            "sizeM": _vec(self.q(S + "Screen.getSize", handle=handle)),
            "contentResolution": self.q(S + "Screen.getContentResolution", handle=handle),
            "visible": self.q(S + "Screen.getIsVisible", handle=handle),
        })

    def import_model(
        self,
        file_path: str,
        led: bool = True,
        name: str | None = None,
        position: list[float] | None = None,
        preserve_meshes: bool = False,
    ) -> str:
        params: dict[str, Any] = {"filePath": file_path, "isActiveScreen": bool(led), "preserveMeshes": bool(preserve_meshes)}
        if name:
            params["name"] = name
        for axis, value in zip("xyz", _three("position", position) or []):
            params[f"{axis}Pos"] = float(value)
        handle = self._call(S + "addScreenFromFile", params)
        if not handle:
            raise ToolError(f"Pixera did not import {file_path!r} (missing file or unsupported format?).")
        try:
            screen_name = self.q(S + "Screen.getName", handle=handle)
        except ToolError:
            screen_name = None  # several meshes: the handle is a transformation node
        return render({"handle": handle, "name": screen_name or name, "led": led,
                       "screens": self.q(S + "getScreenNames")})


# --- MCP registration -----------------------------------------------------------

READ = ToolAnnotations(readOnlyHint=True, openWorldHint=False)
WRITE = ToolAnnotations(readOnlyHint=False, destructiveHint=False, openWorldHint=False)


def register(server: MCPServer, wf: Workflows) -> None:
    @server.tool(annotations=READ, structured_output=False)
    def pixera_overview() -> str:
        """Start here: project name, timelines (mode, time, layers), screens and resource counts."""
        return wf.overview()

    @server.tool(annotations=READ, structured_output=False)
    def pixera_resources(folder: str | None = None, details: bool = False) -> str:
        """List resources with their paths (e.g. "Media/Test Patterns/LED_Wall (2700x830)") and type.

        folder limits the list to one folder. details adds resolution and file path (one extra
        call per resource)."""
        return wf.resources(folder, details)

    @server.tool(annotations=READ, structured_output=False)
    def pixera_timeline(name: str) -> str:
        """One timeline in full: mode and time, every layer (path, media, opacity, volume, mute,
        position, rotation, size in px, screen groups, clips in seconds) and its cues."""
        return wf.timeline(name)

    @server.tool(annotations=READ, structured_output=False)
    def pixera_screens() -> str:
        """All screens and LED objects: position, rotation, scale, size in m, content resolution,
        visibility and assigned outputs."""
        return wf.screens()

    @server.tool(annotations=READ, structured_output=False)
    def pixera_outputs(include_disabled: bool = False) -> str:
        """Live systems with graphics cards, enabled outputs (resolution, fps, assigned screens)
        and stream outputs such as Art-Net/sACN."""
        return wf.outputs(include_disabled)

    @server.tool(annotations=READ, structured_output=False)
    def pixera_events() -> str:
        """What changed in Pixera since the last call (transport, timeline positions, cues and
        clips added/changed/removed/applied). Pixera keeps the changes until they are fetched."""
        return wf.events()

    @server.tool(annotations=WRITE, structured_output=False)
    def pixera_transport(timeline: str, action: str, seconds: float | None = None) -> str:
        """Play, pause, stop, toggle or seek a timeline by name.

        action: play | pause | stop | toggle | seek. seconds jumps to that time (needed for seek,
        optional with play/pause/stop). Returns mode and time afterwards."""
        return wf.transport(timeline, action, seconds)

    @server.tool(annotations=WRITE, structured_output=False)
    def pixera_apply_cue(timeline: str, cue: str, blend_seconds: float | None = None) -> str:
        """Apply a cue by name or number (digits) on a timeline, optionally blending over blend_seconds."""
        return wf.apply_cue(timeline, cue, blend_seconds)

    @server.tool(annotations=WRITE, structured_output=False)
    def pixera_assign_resource(layer: str, resource: str) -> str:
        """Make a resource the layer's media. layer: "Timeline.Layer"; resource: path from
        pixera_resources. This sets the layer's live (dominant) resource, not a clip."""
        return wf.assign_resource(layer, resource)

    @server.tool(annotations=WRITE, structured_output=False)
    def pixera_set_layer(
        layer: str,
        opacity: float | None = None,
        volume: float | None = None,
        muted: bool | None = None,
        fade_ms: int | None = None,
        position: list[float] | None = None,
        rotation: list[float] | None = None,
        size: list[float] | None = None,
    ) -> str:
        """Set live values of a layer ("Timeline.Layer"); only the given ones change.

        opacity/volume 0..1 (fade_ms fades them), position [x, y, z], rotation [x, y, z] in degrees,
        size [width, height, depth] in px. Live values are like moving the slider, not keyframes."""
        return wf.set_layer(layer, opacity, volume, muted, fade_ms, position, rotation, size)

    @server.tool(annotations=WRITE, structured_output=False)
    def pixera_add_resource(file_path: str, folder: str = "Media") -> str:
        """Add a media file (path on the Pixera machine) to a resource folder; returns its resource path."""
        return wf.add_resource(file_path, folder)

    @server.tool(annotations=WRITE, structured_output=False)
    def pixera_relink_resource(resource: str, file_path: str) -> str:
        """Point an existing resource at another file (keeps its place in timelines). Shows the
        file path before and after."""
        return wf.relink_resource(resource, file_path)

    @server.tool(annotations=WRITE, structured_output=False)
    def pixera_refresh(path: str) -> str:
        """Reload a resource, or every resource of a folder, from disk and rebuild its preview.
        Fixes blurry or outdated previews after a file or resolution change."""
        return wf.refresh(path)

    @server.tool(annotations=WRITE, structured_output=False)
    def pixera_set_screen(
        screen: str,
        position: list[float] | None = None,
        rotation: list[float] | None = None,
        scale: list[float] | None = None,
        size: list[float] | None = None,
        content_resolution: list[int] | None = None,
        visible: bool | None = None,
    ) -> str:
        """Change a screen or LED object by name; only the given values change.

        position/size in m, rotation in degrees, content_resolution [width, height] in px.
        Returns all values afterwards."""
        return wf.set_screen(screen, position, rotation, scale, size, content_resolution, visible)

    @server.tool(annotations=WRITE, structured_output=False)
    def pixera_import_model(
        file_path: str,
        led: bool = True,
        name: str | None = None,
        position: list[float] | None = None,
        preserve_meshes: bool = False,
    ) -> str:
        """Import a 3D file (obj, fbx, gltf; path on the Pixera machine) into the venue.

        led=true creates an LED object (takes outputs, Art-Net), false a projection screen.
        position in m. preserve_meshes keeps one screen per mesh. Screens cannot be deleted
        through the API, so remove a wrong import in Pixera."""
        return wf.import_model(file_path, led, name, position, preserve_meshes)
