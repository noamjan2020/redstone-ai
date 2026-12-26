# Install Redstone AI on Windows

The Fabric mod creates a dedicated Creative lab. A separate Python bridge gives an MCP client access to that lab. **You choose the client and the AI model.** No model, game license, API credits or subscription come with this release. Your provider may charge for prompts, tool results and images. Check its privacy settings and pricing before connecting it.

## 1. Prepare a private folder

Use Windows x64 with [Python 3.12](https://www.python.org/downloads/windows/) available as `python`. You also need a licensed copy of [Minecraft Java Edition](https://www.minecraft.net/download), the official launcher, [Fabric Loader](https://fabricmc.net/use/installer/) 0.20.1 and [Fabric API](https://www.curseforge.com/minecraft/mc-mods/fabric-api) 0.170.1+26.4.1. Use Java 25. The JDK is needed only when [building from source](DEVELOPMENT.md).

1. Sign in through the Minecraft Launcher, run Java Edition **26.4.1** once and quit. Install the matching Fabric client profile.
2. Download the [release](https://github.com/noamjan2020/redstone-ai/releases). Extract the companion files into a new private, writable folder. The folder containing `configure.py` is the root. Keep it outside shared and synced folders. Never use your normal `.minecraft` folder or point it at an existing world.
3. Open a terminal in that root and run `python configure.py detect`. It checks version filenames in the default Windows launcher directory and lists candidate JAR names under `lab\mods`. Custom profiles may be missed. A filename match cannot validate file contents.
4. Use **Install.cmd** for guided setup, or follow the manual steps below. The script asks before installing Python packages, enabling access and registering with Codex. It does not install the game, mods, launcher, AI client or model.

## 2. Choose access

**Enabling access gives trusted MCP clients permission to read and change the entire dedicated work area.** They can read inventories, signs, traces, built structures, engineering records and tool output, including local paths. This information may go to your AI provider. Keep personal information out of the lab. Keep tool confirmations enabled in your client. Do not give untrusted clients shell or filesystem access.

For manual setup, use the same Python interpreter throughout.

```powershell
python -m pip install -r requirements.txt
python configure.py enable
```

Images are off by default. If you want screenshot review, diagrams or reference analysis, run `python configure.py images-on`. This permits in-game framebuffer captures and sharing of images from this lab with your MCP client and possibly its provider. The mod never accesses a webcam, microphone or desktop. Only put images you may share into `data\references`. Use `python configure.py images-off` to revoke permission. Previously saved images and records remain on disk.

## 3. Launch the dedicated profile

1. Put **only** the matching Fabric API JAR and `redstone-ai-0.3.0-beta.1.jar` in the new `lab\mods` folder. Do not put the ZIP, wrapper or Python files there.
2. In the launcher, create a separate installation using the Fabric version above. Set **Game Directory** to the exact `lab` path printed by `detect`. Leave your usual installation unchanged.
3. Start this profile. The visual client should open `RedstoneAI-Lab` in Creative mode with simulation frozen. Finish any first-run Minecraft prompts. Press **K** for the dashboard. Close menus before taking pictures.
4. For optional windowless use, quit the visual session and add `-Dredstoneai.headless=true` to this profile's JVM arguments. Preserve its existing arguments. Relaunch. Remove that flag and restart to see the world again. This mode runs a local simulation without players or a renderer. It saves and exits after five idle minutes by default. Use one instance at a time.

The game starts through your launcher. The `lab_open` tool connects to a running instance. It cannot sign in, launch a closed profile or switch modes for you.

## 4. Connect your client

**Codex** users can run `python configure.py codex` and restart Codex. This adds a stdio server named `redstone_ai` to the current user's configuration, respecting `CODEX_HOME`. It leaves a different registration untouched. If you moved the project, edit your existing entry using [the TOML example](../examples/codex-mcp.toml). Do not add a second entry with the same name.

**Other stdio hosts** can use [the JSON example](../examples/mcp.json) as a starting point. Replace both paths. Get the Python path with `python -c "import sys; print(sys.executable)"`. Where supported, set a tool timeout of 390 seconds. The MCP Python SDK 0.9.1 was also tested as a client. Other hosts may use different config keys, tool limits and image handling.

Try this first.

> Connect with lab_open and status. Tell me the active world, mode, tick and bounds. Inspect [3,28,0]. Do not edit anything.

Expect `RedstoneAI-Lab`, `26.4.1` and `visual` or `headless`. To try a small build, use this prompt.

> In the lab, check the box from [0,25,-3] to [7,31,3] for blocks and decorations. Stop if occupied. Save a named checkpoint. Place one redstone block beside a lamp at [3,28,0]. Step four ticks, inspect the lamp and report its lit state. Restore the checkpoint and verify zero changed cells.

## Interrupt or disconnect

Use **K → Emergency stop**, the `stop` tool or `python configure.py stop`. This latches the lab, including across restarts. After inspecting the situation, run `python configure.py reset-stop` yourself while the lab is open. The simulation stays frozen. This reset is deliberately absent from MCP. Review `memory_search` and `build_status` for unfinished work before continuing. A recovery or restore may overwrite subsequent edits inside its box.

To shut down, save and quit or ask the client to call `lab_close`. To revoke both permissions, run `python configure.py disable`. Remove the MCP entry from your client if no longer needed. Back up `lab\saves` and `data` privately while closed before moving, upgrading or removing a lab. Checkpoints restore bounded regions only. Keep full backups.

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| Vanilla title screen, no dashboard | Verify the selected Fabric installation, exact game directory, mod pair and local enable step. Restart after enabling. |
| Unmarked world refused | Preserve the directory. Start with a fresh extraction in a different empty folder. Never fabricate a marker. |
| Lab unavailable | Launch the correct profile and wait for Creative mode. Close menus, stay in the overworld and keep LAN sharing off. Check the dedicated `lab\logs\latest.log` locally. |
| No tools | Restart the client, check both absolute paths and confirm the Python interpreter has both packages. Keep `redstone_mcp.py` attached to its stdio host. |
| Image access disabled | Choose whether to enable images locally. Use visual mode for real screenshots. **K** releases a live camera override. |
| Lab paused when switching apps | Toggle Minecraft's pause-on-lost-focus preference using **F3 + P** if needed. Keep the window visible while rendering. |
| Mod conflict | Use only the two specified JARs and the exact tested game version. Do not mix loaders or run this lab on a public server. |

Never post `data\endpoint.json`, your private client configuration, raw logs or your save in a public issue.
