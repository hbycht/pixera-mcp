# pixera-mcp

MCP server (Python, stdio) for the PIXERA Native API. Public repo: github.com/hbycht/pixera-mcp, MIT.

## Layout

- `src/pixera_mcp/client.py`: JSON/TCP (dl) client, one kept-alive connection, replies matched by id, monitoring events buffered in `events`.
- `spec.py`: reads `<install>/data/api/pixera_api.json`, index of methods/classes/structs, search, validation. Revision comes from the name of `docs/pixera_api_plain_rev<N>.txt` next to it.
- `safety.py`: read / write / critical by method-name prefix. Each level has its own tool so clients can gate them.
- `trim.py`: parses JSON-in-strings, drops base64, cuts long results.
- `server.py`: `PixeraTools` (logic, tested directly) and `build_server` (MCP layer).
- `tests/`: unit tests with a fake Pixera and an own mini spec (`fixtures.py`). `scripts/smoke.py`: end-to-end against a running Pixera, reads only.

## Commands

- `uv sync`, `uv run pytest`, `uv run python scripts/smoke.py [--host … --port …]`
- Run the server: `uv run pixera-mcp [--host] [--port] [--timeout] [--api-json]`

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
- Void methods reply without `result`.
- A connection Pixera closed is detected before sending (select + recv); no retry after a send went out, so a write is never sent twice.
