# Beta verification

Tested on Windows x64 with Java Edition 26.4.1, Fabric Loader 0.20.1, Fabric API 0.170.1+26.4.1, Java 25 and Python 3.12. The tests used isolated development instances with a local test identity. The normal signed-in Minecraft Launcher flow was not exercised end to end. The development launcher and game libraries are excluded from the release.

| Check | Observed result |
|---|---|
| Clean builds | Repeated Gradle builds produced the same mod JAR. See the SHA-256 below. |
| Offline | 57 tests passed, including permission checks, validation, build planning, camera and test logic. |
| World operations | 22 checks passed in each of the visual and headless instances. These covered reads, edits, signals, structure transfer and recovery. |
| Circuit engineering | 37 checks passed in each mode. Coverage includes timing, trace recording, experiments, reload and stop. |
| Construction | 16 checks passed in each mode. The 2,161-placement job ran in six batches. Pause, rate change, resume, cancellation, restoration, undo and redo were checked. |
| Client interoperability | Codex app-server discovered 76 tools and read the running game. The MCP Python SDK 0.9.1 exercised stdio inspection, construction, capture and restore. Claude Code 2.1.299 reported Connected for the stdio server in an isolated configuration. |
| Image evidence | The [lamp test](docs/gallery/Lamp-test.png) returned a 730,538-byte PNG through MCP matching the local image. The [dashboard](docs/gallery/Dashboard-live.png) shows the lab after restore. |
| Consent and interruption | Image and lab permissions were checked independently. Emergency stop persisted across relaunch. Manual reset left simulation frozen. |

**JAR SHA-256**  
`d2f21c98a3efa71d2fe6476099afb484c525a545c4f885d81eaa2c535db42db9`

**Lamp capture SHA-256**  
`3d83f8f3a4d11a9b3e9a80bcf4b36c1330681e6b1ce0f5a16bdf501ebb8c15b3`

## Limits

The tool count describes registrations. The tests do not cover every call, AI provider, block interaction or mod combination. The [earlier architecture examples](docs/GALLERY.md) come from development builds. Results depend on the assistant, client and world state. Use a clean lab, keep backups, review edits and compare checkpoints. See [developer instructions](docs/DEVELOPMENT.md) to reproduce the tests.
