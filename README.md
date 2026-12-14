# pixera-mcp

An [MCP](https://modelcontextprotocol.io) server that lets AI assistants such as Claude control a running
**PIXERA** media server through its Native API (JSON-RPC over TCP).

> Unofficial project, not affiliated with or endorsed by AV Stumpfl. PIXERA is a trademark of AV Stumpfl GmbH.

## What makes it different

Every PIXERA installation ships a machine-readable description of its own API
(`<install>/data/api/pixera_api.json`: about 980 methods with parameters, types and documentation).
pixera-mcp reads that file at runtime, so it always matches the PIXERA build you run, and uses it to:

- **look methods up** instead of guessing them (`pixera_search`, `pixera_describe`),
- **check every call before it is sent**: unknown method, missing handle, wrong parameter name or type
  are reported with a suggestion, e.g. which methods return a handle of the class you need,
- **sort methods into read, write and critical**, each with its own tool, so your MCP client can ask
  before critical calls (deleting, saving or loading the project, file access, scripts, shutting down
  systems) and run reads without a prompt,
- **keep results small**: JSON returned inside strings is parsed and base64 thumbnails are dropped
  (the resource tree of a small test project shrank from 493,000 to 3,200 characters).

It talks to the model over stdio only and opens no network ports. The API description is never copied
into this repository.

## Requirements

- PIXERA with the Native API enabled (tested with 26.2 R1, API revision 513). The API works with the
  Creator license.
- Python 3.10+ and [uv](https://docs.astral.sh/uv/).

## Set up PIXERA

1. **Settings → API → In**: set one *API Access* to protocol **JSON/TCP (dl)** and port **1400**.
   Choose the adapter the assistant connects through, e.g. *Loopback (127.0.0.1)* when it runs on the
   PIXERA machine. pixera-mcp only speaks the `(dl)` variant (messages end with `0xPX`).
2. **Allowlist**: since PIXERA 25.2 the API answers `Access is not authorized` while
   *Use Control Action Allowlist To Restrict API Access* is on and the list does not allow the
   methods. Allow them, or switch the restriction off.
3. **Restart PIXERA.** Changes to the API settings take effect only after a restart.

## Install

Claude Code:

```sh
claude mcp add pixera -- uvx --from git+https://github.com/hbycht/pixera-mcp pixera-mcp
```

Claude Desktop (`claude_desktop_config.json`) or any other MCP client:

```json
{
  "mcpServers": {
    "pixera": {
      "command": "uvx",
      "args": ["--from", "git+https://github.com/hbycht/pixera-mcp", "pixera-mcp"]
    }
  }
}
```

Options (command-line flag or environment variable):

| Flag | Variable | Default | |
|---|---|---|---|
| `--host` | `PIXERA_HOST` | `127.0.0.1` | PIXERA machine |
| `--port` | `PIXERA_PORT` | `1400` | JSON/TCP (dl) port |
| `--timeout` | `PIXERA_TIMEOUT` | `10` | seconds per call |
| `--api-json` | `PIXERA_API_JSON` | found under `C:\Program Files\Pixera\*` | `pixera_api.json` or install folder |

With several PIXERA versions installed, the description whose revision matches the running PIXERA is
used. When PIXERA runs on another machine, copy its `data/api/pixera_api.json` (with the `docs` folder
next to it, for the revision) and point `--api-json` at the copy.

## Tools

### Workflow tools

They take names and paths instead of handles, report what does not exist together with what does, and
read the result back after every change.

| Tool | Level | Purpose |
|---|---|---|
| `pixera_overview` | read | project, timelines (mode, time, layers), screens, resource counts |
| `pixera_resources` | read | resource paths and types; optionally resolution and file path |
| `pixera_timeline` | read | one timeline: layers (media, opacity, volume, transform, screen groups, clips in seconds) and cues |
| `pixera_screens` | read | screens and LED objects: position, rotation, scale, size, content resolution, outputs |
| `pixera_outputs` | read | live systems, graphics cards, enabled outputs with assigned screens, Art-Net/sACN streams |
| `pixera_events` | read | what changed since the last call (transport, positions, cues, clips) |
| `pixera_transport` | write | play, pause, stop, toggle or seek a timeline |
| `pixera_apply_cue` | write | apply a cue by name or number, optionally blended |
| `pixera_assign_resource` | write | set a layer's media |
| `pixera_set_layer` | write | opacity, volume (with fade), mute, position, rotation, size |
| `pixera_add_resource` | write | add a media file to a folder |
| `pixera_relink_resource` | write | point a resource at another file |
| `pixera_refresh` | write | reload a resource or folder from disk and rebuild its preview |
| `pixera_set_screen` | write | position, rotation, scale, size, content resolution, visibility |
| `pixera_import_model` | write | import an obj/fbx/gltf as LED object or projection screen |

### API tools

For everything the workflow tools do not cover.

| Tool | Level | Purpose |
|---|---|---|
| `pixera_status` | read | target, reachability, API revision, project, license, description in use |
| `pixera_search` | read | find methods by English terms, e.g. `layer opacity` |
| `pixera_describe` | read | a method in full, all methods of a class, or a namespace |
| `pixera_query` | read | call a read-only method (`get…`, `is…`, `has…`) |
| `pixera_call` | write | call a method that changes PIXERA; refuses critical ones |
| `pixera_call_critical` | critical | delete, save/load project, files, scripts, stop/restart/shut down systems |

Class methods take the object's handle: `{"handle": 4118286458774133, ...}`. Name-based shortcuts live
in `Pixera.Compound` (resources as `Media/Folder/file.png`, layers as `Timeline.Layer`).

Suggested Claude Code permissions (`.claude/settings.json`):

```json
{
  "permissions": {
    "allow": ["mcp__pixera__pixera_status", "mcp__pixera__pixera_search",
              "mcp__pixera__pixera_describe", "mcp__pixera__pixera_query",
              "mcp__pixera__pixera_overview", "mcp__pixera__pixera_resources",
              "mcp__pixera__pixera_timeline", "mcp__pixera__pixera_screens",
              "mcp__pixera__pixera_outputs", "mcp__pixera__pixera_events"],
    "ask": ["mcp__pixera__pixera_call_critical"]
  }
}
```

## Development

```sh
uv sync
uv run pytest                    # unit tests, no PIXERA needed
uv run python scripts/smoke.py   # end-to-end against a running PIXERA (reads only)
```

## License

MIT, see [LICENSE](LICENSE).
