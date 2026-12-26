# Using the lab

## Which clients work?

Codex discovered the tools and made live calls. The MCP Python SDK also exercised the server over stdio. Claude Code 2.1.299 reported a successful MCP connection during a local health check. That check did not exercise a paid model, image rendering in Claude or a complete Claude task.

To try the same connection in a trusted Claude Code project, run the following with the full paths to the interpreter that has the dependencies and the extracted companion. Use [the JSON example](../examples/mcp.json) for other hosts, adapting the keys as needed.

```powershell
claude mcp add redstone_ai -- "C:\Programs\Python312\python.exe" -B "C:\MinecraftLabs\RedstoneAI\redstone_mcp.py"
claude mcp list
```

The sample paths need replacing. Keep the bridge attached to one lab. The client supplies the model and decides which tool calls require confirmation.

## What should I ask?

**Measure a delay**

> Survey an unused test bay. Checkpoint it. Build a lever, repeater and lamp on solid supports. Record outgoing power and the lamp's lit state on every tick. Find a repeater setting that lights the lamp after four game ticks. Show the measured timeline, restore the bay and verify it.

**Review a build**

> Survey a free site, then propose a compact observatory with an accessible stairway. Show a preview and wait for my approval. Checkpoint before construction. Inspect the finished silhouette at dusk from opposite corners, check the stair clearance and release the camera.

**Reuse work**

> Search local engineering memory for a passing test. Show its inputs and expected outputs. Check the current coordinates before proposing a replay. Do not write until I confirm.

## Can I use a favorite survival world?

The supported workspace is a marked single-player Creative lab. Keep it separate. Use `export_structure` for a settled selection with no moving pistons, then test in a disposable copy. Keep the originals backed up. Entities, container data and pending updates are outside the transfer format.

## Why is the circuit stationary?

The lab starts frozen. Close menus. Use `step` to advance a precise number of ticks or `resume` for real-time movement. A paused construction job has a separate `build_control` resume action. After a stop, inspect the lab and follow the [reset instructions](INSTALL.md).

## What happens after a disconnect?

An interrupted edit may already have reached Minecraft. Reconnect to the same lab, read status, inspect jobs and check pending experiments. Compare the live region to the checkpoint before retrying anything. Restoration overwrites that region and cannot undo effects outside it.

## Why are my screenshots unavailable?

Rendering needs a visible game window with menus closed. Image access includes diagrams and reference images. Only opt in if you are comfortable sharing them with the client. See [camera controls](visuals.md) and [setup diagnostics](INSTALL.md).
