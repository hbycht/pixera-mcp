# pixera-mcp

MCP server (Python, stdio) for the PIXERA Native API. Public repo: github.com/hbycht/pixera-mcp, MIT.

## Layout

- `src/pixera_mcp/client.py`: JSON/TCP (dl) client, one kept-alive connection, replies matched by id, monitoring events buffered in `events`.
- `spec.py`: reads `<install>/data/api/pixera_api.json`, index of methods/classes/structs, search, validation. Revision comes from the name of `docs/pixera_api_plain_rev<N>.txt` next to it.
- `safety.py`: read / write / critical by method-name prefix. Each level has its own tool so clients can gate them.
- `trim.py`: parses JSON-in-strings, drops base64, cuts long results.
- `server.py`: `PixeraTools` (API tools, tested directly), `checked_call` (validate + call), `build_server` (MCP layer).
- `workflows.py`: `Workflows` (name/path based tools; every call goes through `checked_call`) and `register`.
- `tests/test_workflows.py::test_every_call_matches_the_installed_api` checks every call the workflow tools make against the real `pixera_api.json` (skipped without a Pixera install). Run it after adding a workflow.
- `tests/`: unit tests with a fake Pixera and an own mini spec (`fixtures.py`). `scripts/smoke.py`: end-to-end against a running Pixera, reads only.

## Commands

- `uv sync`, `uv run pytest`, `uv run python scripts/smoke.py [--host … --port …]`
- Run the server: `uv run pixera-mcp [--host] [--port] [--timeout] [--api-json]`
- To use this checkout from an MCP client, register `.venv/Scripts/python.exe -m pixera_mcp.server`, not `pixera-mcp.exe`: a running exe blocks `uv sync` (os error 32). While it runs, use `uv run --no-sync` and `uv lock`.

## Conventions

- Code, docs and tool texts in English.
- Never commit AV Stumpfl material (`pixera_api.json`, docs, examples). Tests use the fixture spec.
- Do not send anything to Pixera that changes it from tests or the smoke script.

## Pitfalls

- MCP SDK is v2: `from mcp.server.mcpserver import MCPServer`, `ToolAnnotations` from `mcp_types`. Expected failures must raise `ToolError`; any other exception reaches the client only as "Error executing tool …". Sync tools run in worker threads (hence the client lock).
- `pixera_api.json` starts with a UTF-8 BOM: read with `utf-8-sig`.
- Pixera API protocols: `JSON/TCP` uses a `pxr1` + length header, `JSON/TCP (dl)` the `0xPX` delimiter. Only `(dl)` is supported. A wrong mode shows up as a timeout.
- Since 25.2 the API is blocked while the Control Action Allowlist is on and empty: `Access is not authorized.` (code -32602).
- API setting changes need a Pixera restart. The API binds to the chosen adapter only (e.g. not 127.0.0.1 when set to Ethernet).
- Class methods need `handle`, except `getInst` / `getHandleFromInstancePath`. The spec's `deliver` field names the class of returned handles; `filter` the resource types a method applies to.
- Void methods reply without `result` or with `result: 1` (seen for `resetOpacity`, `Resource.replace`).
- Lookups by unknown name (`getTimelineFromName`, `getScreenWithName`, `Layer.getInst`, `getResourceByName`) return handle `0`, not an error.
- Many getters return JSON inside a string; `getCueInfosAsJsonString` returns the string `"null"` without cues.
- Layer values: `getLayerJsonDescrip` gives `Media` as resource path, `Size` in px with `_min`/`_max` limits; node `Size` values are ordered W, H, D. Clip times in `Layer.getJsonDescrip` are frames.
- Monitoring (`pollMonitoring`): per connection, kept until polled, returns `1` when empty. Positions and countdowns in frames. Undocumented subject seen: `timelinePositionChangedManually`. Event mode pushes messages with `id: -1`, `type: monEvent`.
- `Screens.addScreenFromFile(isActiveScreen=true)` creates an LED object. Screens have no remove method in the API.
- Output handles have an empty instance path; `pixera_outputs` pairs `LiveSystem.getStructureJson` with `GraphicsDevice.getAllOutputs` by index.
- A connection Pixera closed is detected before sending (select + recv); no retry after a send went out, so a write is never sent twice.
