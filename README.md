# iOS Simulator MCP

An [MCP (Model Context Protocol)](https://modelcontextprotocol.io/) server that provides tools to interact with the iOS Simulator. Take screenshots, inspect UI hierarchy, tap, swipe, type, set GPS location, and more.

Works with any MCP-compatible client, including [Claude Code](https://docs.anthropic.com/en/docs/claude-code), [Claude Desktop](https://claude.ai/download), and [others](https://modelcontextprotocol.io/clients).

## Quick Start

```bash
# 1. Install prerequisites
xcode-select --install
brew tap facebook/fb
brew install idb-companion uv pipx
pipx ensurepath
pipx install fb-idb --python python3.11

# 2. Clone and install the MCP
git clone https://github.com/whitesmith/ios-simulator-mcp.git ~/ios-simulator-mcp
cd ~/ios-simulator-mcp
uv sync

# 3. Add to Claude Code settings (see Configuration section below)
claude mcp add ios-simulator \
  -- uv run --directory ~/ios-simulator-mcp ios-simulator-mcp

# 4. Restart Claude Code
```

## Architecture

This MCP uses two underlying tools:

| Tool | Source | Used For |
|------|--------|----------|
| `xcrun simctl` | Built into Xcode | Simulator management, screenshots, location, URLs |
| `idb` | Facebook IDB | UI interactions (tap, swipe, type), UI hierarchy, app management |

## Prerequisites

### 1. Xcode Command Line Tools

```bash
xcode-select --install
```

### 2. Facebook IDB (iOS Development Bridge)

IDB is required for UI interactions (tap, swipe, type, UI hierarchy). It has **two components** that must both be installed:

#### a) idb-companion (the backend service)

```bash
brew tap facebook/fb
brew install idb-companion
```

#### b) idb CLI (the command-line interface)

The `idb` command comes from the `fb-idb` Python package. Install it globally with pipx:

```bash
# Install pipx if you don't have it
brew install pipx
pipx ensurepath

# Install fb-idb globally (use Python 3.11 for compatibility)
pipx install fb-idb --python python3.11
```

> **Note**: The `fb-idb` package has compatibility issues with Python 3.14. Use Python 3.11 or 3.12.

#### Verify IDB installation

```bash
# Check idb-companion
which idb_companion
# Should output: /opt/homebrew/bin/idb_companion

# Check idb CLI
which idb
# Should output: ~/.local/bin/idb

# Test connectivity
idb list-targets
# Should list all available simulators
```

### 3. uv (Python package manager)

```bash
brew install uv
```

## Installation

Clone the repository and install dependencies:

```bash
git clone https://github.com/whitesmith/ios-simulator-mcp.git ~/ios-simulator-mcp
cd ~/ios-simulator-mcp
uv sync
```

## Configuration

### Claude Code

The quickest way is using the CLI:

```bash
claude mcp add ios-simulator -- uv run --directory /Users/yourname/ios-simulator-mcp ios-simulator-mcp
```

Or manually add to `~/.claude/settings.json` (global) or `.mcp.json` in your project root (project-specific):

```json
{
  "mcpServers": {
    "ios-simulator": {
      "command": "uv",
      "args": ["run", "--directory", "/Users/yourname/ios-simulator-mcp", "ios-simulator-mcp"]
    }
  }
}
```

Replace `/Users/yourname/ios-simulator-mcp` with the absolute path where you cloned the repository.

> **Note**: Use an absolute path (e.g., `/Users/yourname/ios-simulator-mcp`), not `~`, since JSON values are not processed by a shell.

Then restart Claude Code or run `/mcp` to reload MCP servers.

### Claude Desktop

Add to your Claude Desktop config file (`~/Library/Application Support/Claude/claude_desktop_config.json`):

```json
{
  "mcpServers": {
    "ios-simulator": {
      "command": "uv",
      "args": ["run", "--directory", "/Users/yourname/ios-simulator-mcp", "ios-simulator-mcp"]
    }
  }
}
```

Then restart Claude Desktop.

## Available Tools

### Simulator Management

| Tool | Description |
|------|-------------|
| `list_simulators` | List all available simulators with state and UDID |
| `list_device_udids` | JSON with `all` and `booted` UDID lists |
| `boot_simulator` | Boot by `udid` or a device name that matches exactly one simulator |
| `get_device_info` | Get info about the simulator named by `udid` (required) |
| `shutdown_simulator` | Shut down by `udid`/unique `device_name`, or `all=true` |

Every device tool below also requires `udid`. The server never guesses or
reuses a previously selected device: without `udid` a call fails and lists the
Booted simulators, so an operation cannot land on the wrong one. Use
`list_device_udids` to discover UDIDs.

### Screenshots & UI Inspection

| Tool | Description |
|------|-------------|
| `screenshot` | Capture screenshot (returns image for visual inspection) |
| `get_ui_hierarchy` | Get UI element tree with positions and labels |
| `start_screen_recording` | Start `.mp4` screen recording (stop with `stop_screen_recording`) |
| `stop_screen_recording` | Stop active recording and return the saved path |
| `record_screen` | Record for a fixed duration, then stop and return the path |

### User Interactions

| Tool | Description |
|------|-------------|
| `tap` | Tap at x,y coordinates |
| `long_press` | Long press at coordinates |
| `swipe` | Swipe from one point to another |
| `type_text` | Type text into focused field |
| `tap_and_type` | Tap on field then type |
| `press_button` | Press hardware button (home, lock, siri, volume) |
| `shake` | Trigger shake gesture |

### App Management

| Tool | Description |
|------|-------------|
| `launch_app` | Launch app by bundle ID |
| `terminate_app` | Kill running app |
| `install_app` | Install .app bundle |
| `uninstall_app` | Uninstall app by bundle ID |
| `open_url` | Open URL (great for deep links) |

### Location

| Tool | Description |
|------|-------------|
| `set_location` | Set GPS coordinates |
| `clear_location` | Clear simulated location |

### Utility

| Tool | Description |
|------|-------------|
| `wait` | Wait for specified seconds |

## Usage Examples

Once configured, your MCP client can use these tools automatically. Here are some examples with Claude Code:

### Choosing a device

```
1. list_device_udids
2. boot_simulator with udid="<UDID>"   (only if not Booted)
3. screenshot with udid="<UDID>"
4. tap with udid="<UDID>", x=100, y=200
```

### Visual verification after implementing a feature

```
Claude: Let me check how the new balance screen looks.
[Uses screenshot with udid="<UDID>"]
Claude: I can see the balance card is displaying correctly with the $50.00
amount. However, the "Add Funds" button appears to be cut off on the right edge.
Let me fix the padding...
```

### Testing a flow

```
Claude: I'll test the login flow.
[Uses launch_app with udid="<UDID>", bundle_id "com.example.myapp"]
[Uses screenshot with udid="<UDID>"]
[Uses get_ui_hierarchy with udid="<UDID>"]
[Uses tap_and_type with udid="<UDID>"]
[Uses tap with udid="<UDID>"]
[Uses wait for 2 seconds]
[Uses screenshot with udid="<UDID>"]
```

### Testing location-based features

```
Claude: Let me test the pickup location feature in San Francisco.
[Uses set_location with udid="<UDID>", lat=37.7749, lng=-122.4194]
[Uses screenshot with udid="<UDID>"]
```

## Troubleshooting

### MCP tools not appearing in Claude Code

1. Check that the MCP is configured in `~/.claude/settings.json` or `.mcp.json`
2. Restart Claude Code or run `/mcp` to reload servers
3. Check for errors in the MCP server startup

### "idb: command not found"

This is the most common issue. The `fb-idb` Python package must be installed globally, not just in the MCP's virtual environment:

```bash
# Install pipx if needed
brew install pipx
pipx ensurepath

# Install fb-idb globally with Python 3.11 (3.14 has compatibility issues)
pipx install fb-idb --python python3.11

# Verify
which idb  # Should show ~/.local/bin/idb
```

### "No simulator specified"

Device tools require `udid`. Call `list_device_udids` to see `all` and
`booted` devices, then pass the chosen `udid` on every device tool. The server
never falls back to a previously selected or first-Booted simulator.

If the target is not booted yet, use:
```
boot_simulator with udid="<UDID>"
# or
boot_simulator with device_name="iPhone 16 Pro"
```

A `device_name` that matches more than one simulator is rejected; pass `udid`
in that case.

Or boot one manually:
```bash
xcrun simctl boot "iPhone 16"
```

### IDB connection issues

Restart the idb companion:
```bash
idb kill
idb_companion --udid <simulator-udid>
```

Or connect manually:
```bash
idb connect <simulator-udid>
```

### UI hierarchy returns empty

Make sure the simulator has an app open. The accessibility tree may be empty on the home screen or system dialogs.

### Screenshots fail

Ensure the simulator is fully booted and visible. Test with:
```bash
xcrun simctl io booted screenshot /tmp/test.png
```

### Python version issues with fb-idb

If you see errors like `RuntimeError: There is no current event loop`, you're likely using Python 3.14 which has asyncio changes incompatible with fb-idb. Reinstall with an older Python:

```bash
pipx uninstall fb-idb
pipx install fb-idb --python python3.11
```

## Development

```bash
cd ~/ios-simulator-mcp
uv sync
uv run ios-simulator-mcp  # runs the server directly (for testing)
```

## How It Works

When the MCP client calls a tool:

1. **Simulator management** (`list_simulators`, `boot_simulator`) uses `xcrun simctl`
2. **Screenshots** use `xcrun simctl io <udid> screenshot`
3. **UI interactions** (`tap`, `swipe`, `type_text`) use `idb ui` commands
4. **UI hierarchy** uses `idb ui describe-all` to get the accessibility tree
5. **App management** (`launch_app`, `terminate_app`) uses `idb` commands
6. **Location** uses `xcrun simctl location`

The MCP never picks a simulator: every device tool requires `udid`.
`boot_simulator` accepts a `udid` or a device name that matches exactly one
simulator, and `shutdown_simulator` requires `udid`, a unique `device_name`, or
`all=true`.

## Limitations

- **macOS only** - iOS Simulator only runs on macOS
- **Simulator only** - Does not support physical iOS devices (idb does, but this MCP is configured for simulators)
- **UI hierarchy on app screens** - The accessibility tree may be empty or limited on the home screen, system dialogs, or apps without accessibility labels
- **Coordinate-based interactions** - Taps and swipes use absolute coordinates; you'll need to use `get_ui_hierarchy` to find element positions
- **No gesture recording** - Complex multi-touch gestures are not supported
- **Screenshot size** - Screenshots are compressed to JPEG and capped at ~2MB for efficient transmission

## License

[MIT](LICENSE)
