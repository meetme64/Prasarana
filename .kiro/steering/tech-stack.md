# Tech Stack

This workspace hosts `prasarana-mcp`, a local Python MCP server exposing
Prasarana (RapidKL) transit tools to Kiro.

## Environment

- **Language:** Python 3.14 (via Homebrew's `python@3.14`)
- **Virtual environment:** `prasarana-mcp/.venv`. Always use its interpreter
  (`prasarana-mcp/.venv/bin/python3`) or `source prasarana-mcp/.venv/bin/activate`
  — do not install packages into the system Python.
- **Dependencies** (see `pip freeze` in the venv for exact pins):
  - `mcp` — MCP server SDK
  - `gtfs-realtime-bindings` — decodes GTFS-Realtime protobuf feeds
  - `requests` — HTTP client for the upstream API
  - `geopy` — geodesic distance calculations

## Known environment quirk: building `cryptography` from source

`mcp` depends on `pyjwt[crypto]`, which needs the `cryptography` package.
As of Python 3.14 on this machine, PyPI has no prebuilt wheel for
`cryptography`, so `pip install` falls back to building it from source, which
requires a Rust toolchain. Rust was installed via `rustup` (minimal profile,
stable channel) specifically to satisfy this build. If this environment is
ever recreated from scratch, re-run:

```
curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh -s -- -y --default-toolchain stable --profile minimal
```

before `pip install`, or pin to a Python version with prebuilt `cryptography`
wheels to avoid this step entirely.

## MCP SDK version note: v1 vs v2

The installed `mcp` package is v2, where `mcp.server.fastmcp.FastMCP` from v1
tutorials/examples **does not exist**. Use
`mcp.server.mcpserver.MCPServer` instead — same `@server.tool()` decorator
and `.run(transport="stdio")` pattern, different import path and class name.
Don't "fix" an import error on `fastmcp` by downgrading `mcp`; update the
import instead, unless there's a specific reason v1 is required.

## MCP configuration

- Workspace config: `.kiro/settings/mcp.json`
- Global config: `~/.kiro/settings/mcp.json`
- Kiro's tool-level permission policy **denies direct agent writes** to
  either file (and other `.kiro/settings/*` paths). This is deliberate — MCP
  entries define commands the IDE will execute. Any change to these files
  must be made by the user directly (editor, or Kiro's MCP UI panel); an
  agent can only read them to validate syntax and point out what to change.
