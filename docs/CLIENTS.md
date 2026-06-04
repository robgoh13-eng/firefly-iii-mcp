# MCP Client Configuration Examples

This server speaks MCP over standard input/output (`stdio`). Most MCP clients use the same shape:

- `command`: executable to launch the server;
- `args`: module or command arguments;
- `env`: environment variables visible only to the MCP server process.

All examples below are placeholders. Replace paths and URLs for your own machine, but keep Firefly tokens outside this repository.

## Required environment

Use a token file instead of an inline token whenever possible:

- `PYTHONPATH=/path/to/firefly-iii-mcp/src` only when running from a source checkout;
- `FIREFLY_BASE_URL=https://firefly.example.test` for your Firefly III base URL;
- `FIREFLY_PAT_FILE=/path/to/firefly-token` pointing to a local `0600` token file outside this repo.

Optional write mode is deliberately separate:

- `FIREFLY_MCP_ENABLE_WRITES=1` enables live execution of guarded write tools, but each live write call still requires `confirm_write: true`.
- Leave it unset for read-only/default operation.

For dry-run client wiring without Firefly credentials, use mock mode instead of a token:

```json
{
  "PYTHONPATH": "/path/to/firefly-iii-mcp/src",
  "FIREFLY_MCP_MOCK": "1"
}
```

## Claude Desktop

Add a server entry to the client's MCP configuration JSON:

```json
{
  "mcpServers": {
    "firefly": {
      "command": "python3",
      "args": ["-m", "firefly_mcp"],
      "env": {
        "PYTHONPATH": "/path/to/firefly-iii-mcp/src",
        "FIREFLY_BASE_URL": "https://firefly.example.test",
        "FIREFLY_PAT_FILE": "/path/to/firefly-token"
      }
    }
  }
}
```

## Cursor

Cursor can use an MCP JSON entry with the same `stdio` launch shape:

```json
{
  "mcpServers": {
    "firefly": {
      "command": "python3",
      "args": ["-m", "firefly_mcp"],
      "env": {
        "PYTHONPATH": "/path/to/firefly-iii-mcp/src",
        "FIREFLY_BASE_URL": "https://firefly.example.test",
        "FIREFLY_PAT_FILE": "/path/to/firefly-token"
      }
    }
  }
}
```

## VS Code MCP-compatible extensions

For extensions that accept `mcpServers` JSON, use the same entry:

```json
{
  "mcpServers": {
    "firefly": {
      "command": "python3",
      "args": ["-m", "firefly_mcp"],
      "env": {
        "PYTHONPATH": "/path/to/firefly-iii-mcp/src",
        "FIREFLY_BASE_URL": "https://firefly.example.test",
        "FIREFLY_PAT_FILE": "/path/to/firefly-token"
      }
    }
  }
}
```

If your extension expects a list instead of an object, keep the same command, args, and env values and adapt only the wrapper shape.

## Cline / Roo Code style clients

Cline, Roo Code, and similar local agent extensions commonly accept named MCP server entries:

```json
{
  "mcpServers": {
    "firefly": {
      "command": "python3",
      "args": ["-m", "firefly_mcp"],
      "env": {
        "PYTHONPATH": "/path/to/firefly-iii-mcp/src",
        "FIREFLY_BASE_URL": "https://firefly.example.test",
        "FIREFLY_PAT_FILE": "/path/to/firefly-token"
      },
      "disabled": false
    }
  }
}
```

## Generic stdio MCP client

If a client asks for individual fields rather than JSON, provide:

| Field | Value |
| --- | --- |
| Transport | `stdio` |
| Command | `python3` |
| Arguments | `-m firefly_mcp` |
| Environment | `PYTHONPATH=/path/to/firefly-iii-mcp/src` |
| Environment | `FIREFLY_BASE_URL=https://firefly.example.test` |
| Environment | `FIREFLY_PAT_FILE=/path/to/firefly-token` |

## Installed package variant

Install from the GitHub repository into the Python environment used by your MCP client:

```bash
pip install 'git+https://github.com/robgoh13-eng/firefly-iii-mcp.git'
```

Or use `pipx` for an isolated command-line install:

```bash
pipx install 'git+https://github.com/robgoh13-eng/firefly-iii-mcp.git'
```

After installing the package, you can omit `PYTHONPATH` and launch the console script:

```json
{
  "mcpServers": {
    "firefly": {
      "command": "firefly-iii-mcp",
      "args": [],
      "env": {
        "FIREFLY_BASE_URL": "https://firefly.example.test",
        "FIREFLY_PAT_FILE": "/path/to/firefly-token"
      }
    }
  }
}
```

Use this only when you know the MCP client process can find the same Python environment where `firefly-iii-mcp` is installed.

## Write-capable example

Only enable this for trusted local-ledger correction workflows:

```json
{
  "mcpServers": {
    "firefly": {
      "command": "python3",
      "args": ["-m", "firefly_mcp"],
      "env": {
        "PYTHONPATH": "/path/to/firefly-iii-mcp/src",
        "FIREFLY_BASE_URL": "https://firefly.example.test",
        "FIREFLY_PAT_FILE": "/path/to/firefly-token",
        "FIREFLY_MCP_ENABLE_WRITES": "1"
      }
    }
  }
}
```

This does not make writes automatic. Live writes still fail unless the named write tool call also includes `confirm_write: true`.

## Verification

After adding or changing a client entry:

1. Restart or reload the MCP client.
2. Confirm the client discovers `firefly_status`.
3. Run `firefly_status` first and verify `auth_configured` is true and `token_source` is `FIREFLY_PAT_FILE` without printing token contents.
4. For read-only operation, verify `write_mode` remains disabled.
5. If writes were intentionally enabled, test that a write call without `confirm_write: true` is rejected before performing any confirmed write.

## Backout

Remove or disable the `firefly` MCP server entry, then restart/reload the client. If only writes are problematic, remove `FIREFLY_MCP_ENABLE_WRITES` and reload before removing the whole server.
