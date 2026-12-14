"""MCP server that exposes the PIXERA Native API."""

from __future__ import annotations

import argparse
import json
import os
import threading
from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp_types import ToolAnnotations

from . import __version__
from .client import PixeraClient, PixeraError
from .safety import Level, classify
from .spec import ApiSpec, Method, choose_spec, locate_specs
from .trim import render
from .workflows import Workflows
from .workflows import register as register_workflows

INSTRUCTIONS = """\
Controls a running PIXERA media server through its Native API (JSON-RPC over TCP).

1. Start with pixera_overview. The workflow tools (pixera_timeline, pixera_resources,
   pixera_screens, pixera_outputs, pixera_events, pixera_transport, pixera_apply_cue,
   pixera_assign_resource, pixera_set_layer, pixera_set_screen, pixera_refresh, ...)
   take names and paths, check them and read the result back. Prefer them.
2. For anything else use the raw API. Look methods up, never guess them:
   pixera_search finds methods by English terms (e.g. "layer opacity"),
   pixera_describe shows a method, a class or a namespace.
3. Paths: resources "Media/Folder/file.png", layers "Timeline.Layer" (a layer group
   adds a level). Class methods need a handle: get one (e.g.
   Pixera.Timelines.getTimelineFromName), then pass {"handle": <int>, ...}.
   pixera_describe on a class lists where its handles come from.
4. Read with pixera_query and change with pixera_call. Use pixera_call_critical only
   after the user has confirmed that exact call: it deletes, saves or loads the
   project, touches files, runs scripts, or stops, restarts or shuts down systems.
5. After a raw change, read the value back to check it.

Transport modes: 1 play, 2 pause, 3 stop. Names must match exactly, including
trailing spaces. Unknown names make Pixera return handle 0.
"""

TOOL_FOR: dict[Level, str] = {
    "read": "pixera_query",
    "write": "pixera_call",
    "critical": "pixera_call_critical",
}


class PixeraTools:
    """The tool logic, independent of the MCP layer so it can be tested directly."""

    def __init__(self, client: PixeraClient, api_json: str | None = None) -> None:
        self.client = client
        self.api_json = api_json
        self._spec: ApiSpec | None = None
        self._spec_error: str | None = None
        self._spec_lock = threading.Lock()

    # --- API description ------------------------------------------------------

    def _revision(self) -> tuple[int | None, str | None]:
        """API revision of the running Pixera, or the reason it could not be read."""
        try:
            return int(self.client.call("Pixera.Utility.getApiRevision")), None
        except PixeraError as exc:
            return None, str(exc)
        except (TypeError, ValueError) as exc:
            return None, f"unexpected reply to getApiRevision: {exc}"

    def spec_or_none(self, live_revision: int | None = None) -> ApiSpec | None:
        with self._spec_lock:
            if self._spec is None and self._spec_error is None:
                locations = locate_specs(self.api_json)
                if not locations:
                    self._spec_error = (
                        "No pixera_api.json found. Install Pixera on this machine or point "
                        "PIXERA_API_JSON (or --api-json) at <Pixera install>/data/api/pixera_api.json."
                    )
                else:
                    if live_revision is None and len(locations) > 1:
                        live_revision, _ = self._revision()
                    chosen = choose_spec(locations, live_revision)
                    assert chosen is not None
                    self._spec = ApiSpec.load(chosen)
            return self._spec

    def spec(self) -> ApiSpec:
        spec = self.spec_or_none()
        if spec is None:
            raise ToolError(self._spec_error or "API description not available.")
        return spec

    # --- tools ----------------------------------------------------------------

    def status(self) -> str:
        info: dict[str, Any] = {"target": self.client.address}
        live, error = self._revision()
        info["reachable"] = live is not None
        if live is None:
            info["error"] = error
        else:
            info["apiRevision"] = live
            for key, method in (("project", "Pixera.Session.getProjectName"), ("license", "Pixera.Utility.getLicenseJson")):
                try:
                    info[key] = self.client.call(method)
                except PixeraError as exc:
                    info[key] = f"<{exc}>"
            if isinstance(info.get("license"), str):
                try:
                    attrs = json.loads(info["license"]).get("attributes", {})
                    info["license"] = {
                        "product": attrs.get("pixeraProductKind"),
                        "outputs": attrs.get("pixeraOutputCount"),
                    }
                except ValueError:
                    pass
        spec = self.spec_or_none(live)
        if spec is None:
            info["apiDescription"] = self._spec_error
        else:
            info["apiDescription"] = {"file": str(spec.source), "revision": spec.revision, "methods": len(spec.methods)}
            if live is not None and spec.revision is not None and spec.revision != live:
                info["warning"] = (
                    f"API description is revision {spec.revision}, Pixera runs {live}. "
                    "Set PIXERA_API_JSON to the matching installation."
                )
        if self.client.events:
            info["bufferedEvents"] = len(self.client.events)
        return render(info)

    def search(self, query: str, limit: int = 15) -> str:
        found = self.spec().search(query, limit=max(1, min(limit, 50)))
        if not found:
            return "No match. Use English API terms (e.g. 'layer opacity', 'resource refresh') or fewer terms."
        return "\n".join(_line(m) for m in found)

    def describe(self, name: str) -> str:
        spec = self.spec()
        name = name.strip()
        method = spec.methods.get(name)
        if method is not None:
            return _describe_method(spec, method)
        if name in spec.classes:
            sources = spec.delivered_by(name)
            lines = [f"class {name}: {len(spec.classes[name])} methods"]
            if sources:
                lines.append("Handles come from: " + ", ".join(m.name for m in sources[:8]))
            lines += [_line(spec.methods[m]) for m in spec.classes[name]]
            return "\n".join(lines)
        members = [m for m in spec.methods.values() if m.owner == name]
        classes = [c for c in spec.classes if c.rsplit(".", 1)[0] == name]
        if members or classes:
            lines = [f"namespace {name}"]
            if classes:
                lines.append("classes: " + ", ".join(classes))
            lines += [_line(m) for m in members]
            return "\n".join(lines)
        hint = spec.suggest(name)
        raise ToolError(f"{name} is no method, class or namespace." + (f" Close: {', '.join(hint)}" if hint else ""))

    def invoke(self, allowed: Level, method: str, params: dict[str, Any] | str | None, max_chars: int) -> str:
        method = method.strip()
        params = _params(params)
        level = classify(method)
        if allowed == "read" and level != "read":
            raise ToolError(f"{method} changes Pixera ({level}). Use {TOOL_FOR[level]}.")
        if allowed == "write" and level == "critical":
            raise ToolError(
                f"{method} is critical. Ask the user to confirm this exact call, then use pixera_call_critical."
            )
        if allowed == "critical" and level != "critical":
            raise ToolError(f"{method} is not critical. Use {TOOL_FOR[level]}.")
        result = self.checked_call(method, params)
        if result is None:
            return "OK (no return value)"
        return render(result, max_chars)

    def checked_call(self, method: str, params: dict[str, Any]) -> Any:
        """Validate against the API description (if available), then call Pixera."""
        spec = self.spec_or_none()
        if spec is not None:
            errors = spec.validate(method, params)
            if errors:
                raise ToolError("Not sent to Pixera:\n- " + "\n- ".join(errors))
        try:
            return self.client.call(method, params)
        except PixeraError as exc:
            raise ToolError(str(exc)) from exc


def _params(params: dict[str, Any] | str | None) -> dict[str, Any]:
    if params is None or params == "":
        return {}
    if isinstance(params, str):
        try:
            params = json.loads(params)
        except ValueError as exc:
            raise ToolError(f"params is no valid JSON: {exc}") from exc
    if not isinstance(params, dict):
        raise ToolError("params must be a JSON object of named parameters.")
    return params


def _first_sentence(doc: str) -> str:
    text = " ".join(doc.split())
    end = text.find(". ")
    return text[: end + 1] if 0 <= end < 160 else text[:160]


def _line(method: Method) -> str:
    doc = _first_sentence(method.doc)
    return f"[{classify(method.name)}] {method.signature()}" + (f"  # {doc}" if doc else "")


def _describe_method(spec: ApiSpec, method: Method) -> str:
    level = classify(method.name)
    lines = [method.signature(), f"level: {level} (use {TOOL_FOR[level]})"]
    if method.doc:
        lines += ["", method.doc, ""]
    if method.needs_handle:
        sources = spec.delivered_by(method.owner)
        lines.append(f"Needs a handle of {method.owner}.")
        if sources:
            lines.append("Handles come from: " + ", ".join(m.name for m in sources[:8]))
    if method.filter:
        lines.append(f"Only for resource types: {method.filter}")
    for param in method.params:
        struct = spec.structs.get(param.base_type)
        if struct:
            lines.append(f"{param.name}: {param.base_type} {{" + ", ".join(f"{p.type} {p.name}" for p in struct) + "}")
    example: dict[str, Any] = {"handle": 123456789} if method.needs_handle else {}
    for param in method.params:
        if not param.optional:
            example[param.name] = _example_value(param.base_type)
    lines.append("example params: " + json.dumps(example))
    return "\n".join(lines)


def _example_value(type_name: str) -> Any:
    if type_name.endswith("[]"):
        return [_example_value(type_name[:-2])]
    return {"int": 0, "uint": 0, "handle": 123456789, "double": 0.0, "float": 0.0, "string": "", "bool": True}.get(
        type_name, None
    )


def build_server(tools: PixeraTools) -> MCPServer:
    server = MCPServer("pixera", instructions=INSTRUCTIONS, version=__version__)
    read_only = ToolAnnotations(readOnlyHint=True, openWorldHint=False)

    @server.tool(annotations=read_only, structured_output=False)
    def pixera_status() -> str:
        """Connection target, reachability, API revision, project, license and the API description in use."""
        return tools.status()

    @server.tool(annotations=read_only, structured_output=False)
    def pixera_search(query: str, limit: int = 15) -> str:
        """Find API methods whose name or documentation contains all terms (English, e.g. "layer opacity").

        Each line: [level] return type, full method name and parameters, first doc sentence.
        "-> Class" after the return type names the class of the returned handle(s)."""
        return tools.search(query, limit)

    @server.tool(annotations=read_only, structured_output=False)
    def pixera_describe(name: str) -> str:
        """Full documentation of a method, or all methods of a class (e.g. Pixera.Timelines.Layer)
        or namespace (e.g. Pixera.Compound), including where handles of a class come from."""
        return tools.describe(name)

    @server.tool(annotations=read_only, structured_output=False)
    def pixera_query(method: str, params: dict[str, Any] | str | None = None, max_chars: int = 20000) -> str:
        """Call a read-only API method (get..., is..., has...) and return its result as JSON.

        method: full name, e.g. Pixera.Timelines.getTimelineNames.
        params: named parameters; class methods need {"handle": <int>}.
        Base64 thumbnails are dropped and JSON strings are parsed; the text is cut at max_chars."""
        return tools.invoke("read", method, params, max_chars)

    @server.tool(
        annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, openWorldHint=False),
        structured_output=False,
    )
    def pixera_call(method: str, params: dict[str, Any] | str | None = None, max_chars: int = 20000) -> str:
        """Call an API method that changes Pixera (or reads). Critical methods are refused here.

        The call is checked against the installed API description before it is sent."""
        return tools.invoke("write", method, params, max_chars)

    @server.tool(
        annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=True, openWorldHint=False),
        structured_output=False,
    )
    def pixera_call_critical(method: str, params: dict[str, Any] | str | None = None, max_chars: int = 20000) -> str:
        """Call a critical API method: deleting, saving or loading the project, file access, scripts,
        stopping, restarting or shutting down systems. Only after the user confirmed this exact call."""
        return tools.invoke("critical", method, params, max_chars)

    register_workflows(server, Workflows(tools.checked_call))
    return server


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="pixera-mcp", description="MCP server for the PIXERA Native API (stdio).")
    parser.add_argument("--host", default=os.environ.get("PIXERA_HOST", "127.0.0.1"), help="Pixera API host")
    parser.add_argument("--port", type=int, default=int(os.environ.get("PIXERA_PORT", "1400")), help="JSON/TCP (dl) port")
    parser.add_argument("--timeout", type=float, default=float(os.environ.get("PIXERA_TIMEOUT", "10")), help="seconds")
    parser.add_argument(
        "--api-json",
        default=os.environ.get("PIXERA_API_JSON"),
        help="pixera_api.json or Pixera install folder (default: found under Program Files)",
    )
    parser.add_argument("--version", action="version", version=f"pixera-mcp {__version__}")
    args = parser.parse_args(argv)
    tools = PixeraTools(PixeraClient(args.host, args.port, args.timeout), args.api_json)
    build_server(tools).run("stdio")


if __name__ == "__main__":
    main()
