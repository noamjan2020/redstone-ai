![Redstone AI • Build and test in Minecraft with MCP](art/banner.png)

# Redstone AI

Give an AI assistant a dedicated Creative world where it can build a circuit, flip a lever, record the signal and try a repair. You can freeze Minecraft, step through the change one game tick at a time and restore the test area.

**Public beta · Windows x64 · Minecraft Java Edition 26.4.1 · Fabric Loader 0.20.1 · Fabric API 0.170.1+26.4.1 · Java 25 · Python 3.12**

[Download the complete kit](https://github.com/noamjan2020/redstone-ai/releases/download/v0.3.0-beta.1/Redstone-AI-0.3.0-beta.1.zip) · [Setup guide](docs/INSTALL.md) · [Mod JAR only](https://github.com/noamjan2020/redstone-ai/releases/download/v0.3.0-beta.1/redstone-ai-0.3.0-beta.1.jar) · [Checksums](https://github.com/noamjan2020/redstone-ai/releases/download/v0.3.0-beta.1/SHA256SUMS.txt)

**The JAR contains no AI model.** You need the Python companion, a trusted MCP client and your own model access. A provider may charge for tool calls, text and images. The mod and companion require no paid subscription of their own.

## First experiment

1. Extract the kit into a new private folder. Run **Install.cmd** to check the default installation, install the Python dependencies and choose whether to allow lab access. Codex registration is optional.
2. Follow the [Fabric profile instructions](docs/INSTALL.md). The game directory must be the new `lab` subfolder. Put the supplied mod JAR and the matching Fabric API JAR in `lab/mods`. Never use your normal saves folder.
3. Launch the profile yourself. Press **K** to see the dashboard. Connect your MCP client and try the prompt below.

> Inspect the box from [0,25,-3] to [7,31,3]. If it is empty, save a checkpoint, build a lamp next to a redstone block, step four ticks and inspect the lamp. Report the measured state. Restore the checkpoint and compare the box. Stop if the site is occupied.

| MCP camera test | In-game controls |
|---|---|
| ![Powered lamps in the isolated test world](docs/gallery/Lamp-test.png) | ![K dashboard with restore complete and emergency stop](docs/gallery/Dashboard-live.png) |

[More prompts and troubleshooting](docs/FAQ.md) · [Screenshot gallery](docs/GALLERY.md) · [Verification record](VERIFICATION.md)

## What you can do

| Task | Tools and limits |
|---|---|
| [Inspect a circuit](docs/world.md) | Scan a box, inspect all six faces, read pending ticks, inventory and piston state. A candidate signal path is a hypothesis. Check it against a trace. |
| [Record signals](docs/debugger.md) | Set a breakpoint, advance the simulation and read the ordered events and sampled power. |
| [Run experiments](docs/experiments.md) | Specify inputs and expected observations. Compare repeater delays, replay scenarios and search the local engineering history. |
| [Build](docs/builder.md) | Let an assistant place and verify blocks in batches. Preview complex recipes, adjust speed, pause, cancel and inspect recovery status. |
| [Review architecture](docs/architecture.md) | Save plans, compare viewpoints and check geometry. [Screenshots](docs/visuals.md) need the visual client and explicit image permission. |
| [Transfer a design](docs/world.md) | Import or export single-palette vanilla structures of up to 8,192 cells. This transfers block states only. Use checkpoints for inventories and scheduled ticks. Sponge and Litematica files are unsupported. |

## Control and privacy

![A client talks to the local Python bridge over stdio and to the mod over authenticated loopback](art/connection.png)

The integration is off until enabled locally. Enabling it authorizes edits throughout the dedicated lab from `[-48,16,-48]` through `[47,79,47]`. It does not ask again per block. Keep tool approvals on in your host. Physics can cross a selected boundary. Leave margins and back up the closed lab and its data.

The mod listens on `127.0.0.1` with a per-launch key. Keep the folder private. Other software running as your Windows user may access the same files. Tool results can reach your provider, including signs, inventories, local paths and test records. Image access is separate and off by default.

Use **K → Emergency stop** or `python configure.py stop`. Review any interrupted work before a local reset. To revoke access, run `python configure.py disable` and quit the game. The [setup guide](docs/INSTALL.md) covers recovery and the optional windowless profile.

## Reference and support

[76 MCP tools](docs/tools.md) · [Schemas](docs/tools.json) · [Codex example](examples/codex-mcp.toml) · [JSON example](examples/mcp.json) · [Rebuild from source](docs/DEVELOPMENT.md)

[Changes](CHANGELOG.md) · [Contributing](CONTRIBUTING.md) · [Report a problem](https://github.com/noamjan2020/redstone-ai/issues/new/choose) · [Security](SECURITY.md) · [MIT](LICENSE) · [Dependencies](THIRD_PARTY.md)

Published by [noamjan2020](https://github.com/noamjan2020). AI helped write the implementation, documentation, tests and original graphics. The gallery distinguishes in-game captures from data diagrams. Minecraft imagery remains subject to [Minecraft’s usage guidelines](https://www.minecraft.net/en-us/usage-guidelines).

**Unofficial Minecraft mod. Not approved by or associated with Mojang or Microsoft.**
