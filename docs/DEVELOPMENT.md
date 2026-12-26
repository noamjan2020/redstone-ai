# Build and test

Use Windows x64, Python 3.12 and a JDK 25 installation. The release was built with Temurin 25.0.4+101. Set `JAVA_HOME` to that JDK. The bridge uses Windows file locks. The Gradle wrapper selects 9.3.1. The developer build downloads compile-only inputs from Mojang and Fabric and must be used under the [Minecraft EULA](https://www.minecraft.net/eula). See [third-party notices](../THIRD_PARTY.md).

## Clean build

Run in a fresh checkout from PowerShell.

```powershell
python -m pip install -r requirements.txt
.\gradlew.bat --no-daemon clean build
Get-FileHash .\build\libs\redstone-ai-0.3.0-beta.1.jar -Algorithm SHA256
```

The wrapper distribution checksum is in `gradle/wrapper/gradle-wrapper.properties`. Check the wrapper JAR against the [Gradle checksum list](https://gradle.org/release-checksums/) before executing a new checkout.

`tools/compile_deps.py` downloads the artifacts listed in [compile.json](../tools/compile.json) into `.gradle/redstone-compile` and checks each SHA-256. It extracts only the three Fabric API modules needed on the compiler classpath. Java annotation processing is disabled. The JAR includes the compiled mod, metadata, mixin configuration, icon and MIT license. No game classes, dependencies, wrapper, bridge, test code or saves are packaged into the mod.

Repeat `clean build` and compare hashes on the same toolchain. Gradle uses sorted entries and normalized timestamps. Different JDK builds can emit different bytecode. A missing dependency, failed checksum or unavailable Java toolchain should stop the build. Do not substitute unreviewed JARs. CI repeats the JAR build and runs the offline Python tests on Windows. It does not start Minecraft, sign in, publish artifacts or call an AI model.

## Code map

| Path | Responsibility |
| --- | --- |
| `src/redstoneai/Boot.java` and `Windowless.java` | Optional headless mode, local simulation lifecycle and save handling |
| `src/redstoneai/Lab.java` | Explicit profile permissions, server-thread dispatch, Creative and session guards, test locks, stepping and emergency stop |
| `src/redstoneai/LocalLink.java` | Authenticated, length-prefixed loopback requests with size limits and timeouts |
| `WorldTools`, `WorldPlacement`, `WorldArchive` and `WorldDecor` | Bounded world access, validation, undo, checkpoints, vanilla structures and supported decorations |
| `Trace`, `Visuals` and the mixins | Redstone observations, dashboard and renderer-backed camera tools |
| `redstone_mcp.py` and `bridge/server.py` | Newline-delimited stdio MCP, schema validation, image permissions and request routing |
| `bridge/engine.py`, `architect.py`, `builder.py` and `geometry.py` | Local experiments, architecture records, procedural construction and recovery |

See the [tool reference](tools.md) and [machine-readable schemas](tools.json). A bridge request never needs a Minecraft, Microsoft or AI provider credential. The game chooses an ephemeral port on `127.0.0.1`. It stores a random per-run key in `data/endpoint.json` with an owner-only ACL on Windows NTFS. Same-user processes with filesystem access are inside the trust boundary. Don't expose or proxy this endpoint.

## Test stages

Run `python -B -m unittest discover -s tests` for the offline suite alone. It uses temporary fixtures and includes permission checks.

Live tests modify a Minecraft save. Use a **new disposable installation**, close other tools using its bridge and follow [setup](INSTALL.md). Keep each fixture region empty and use only the two required mods. Run the suites sequentially while the test profile is running.

```powershell
python -B -m tests.world_smoke
python -B -m tests.lab_smoke
python -B -m tests.construction
```

The first suite exercises edits, NBT structures, inventories, signals and restoration. The second includes reload, timing, traces and an intentional emergency stop. Its local test harness resets its own stop to verify recovery. The third tests preview, multi-batch construction, undo, redo, pause, speed, resume and cancellation. Stop on any error. Retain unresolved checkpoints until their regions compare cleanly.

For image QA, use a visual profile, enable images locally, place a simple test fixture and call `capture_view` with a target in the fixture. Verify that the returned PNG matches the capture on disk and inspect the pixels. Release the camera, restore the checkpoint, revoke images and close the lab. Never commit generated lab state or captures that expose player information.
