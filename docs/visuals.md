# Visual tools and dashboard

The Minecraft client produces camera frames. The Python bridge renders diagrams from a single server scan. Neither tool edits the build. Use the server's `inspect`, `sample` and trace tools for timing assertions. A screenshot can lag a world update while the client receives chunks and rebuilds meshes.

## In-game dashboard

Press **K** in the active lab to open the dashboard. Change it under Controls → Key Binds → Miscellaneous → Redstone AI dashboard. Press Esc to return. The screen leaves simulation running unless the server is frozen. Vanilla buttons accept mouse and keyboard input. Hover over a shortened value for its full text.

- **MCP connected** indicates recent authenticated bridge activity within the preceding 30 seconds. A silent session becomes offline until another request arrives.
- Objective, operation, attempt, progress, passed and failed counts come from server status, including updates from `progress` and experiments. The bar shows progress reported by that operation. A single server batch can finish between frames.
- Region and saved checkpoint names indicate the current work area and available restores.
- **Live events** shows recent trace lines in order. Use `trace_start` first. The compact screen omits neighbor rows, so sequence numbers may skip. Use `trace_read` for complete retained details and explicit evidence labels. Timing conflicts and short-pulse warnings are inferences.
- **Pause** freezes simulation. **Resume** restores it. **Undo** restores the preceding editable snapshot. These controls are disabled during a locked test. **Emergency stop** requests a hard stop and leaves a latch. Check the world and issue `python configure.py reset-stop` locally to allow operations again. Reset leaves the simulation frozen.

## Architectural camera

Launch the visual profile and confirm with `lab_open {"mode":"visual"}`. To allow image transfer, review the privacy notes in [Setup](INSTALL.md) and run `python configure.py images-on` locally. The returned PNG dimensions reflect your actual framebuffer.

All coordinates use Minecraft X, Y, Z order. The inspection camera can move through blocks. It never teleports the player. Camera bounds are X/Z −80 to 80 and Y −5 to 135. Structure bounds remain the authorized lab coordinates. Use `position:[x,y,z]` or the three scalar fields `x`, `y`, `z`. Pitch increases downward. A yaw of zero looks south and 180 looks north.

Each exposure uses the same client viewport that the player sees. HUD and crosshair are hidden automatically. The player model is hidden by default. Set `hide_player:false` to permit the player to appear in frame. The renderer can only see geometry loaded on the client. Stay near the lab and keep the window rendering. Do not click to build from the inspection camera. Player controls still act from the player's location.

### Individual frames

| Tool | Arguments and behavior |
| --- | --- |
| `capture_view` | Use an explicit pose, point at a target, frame an inclusive box or send `{}` to capture the current eye. |
| `capture_closeup` | Set `block` to integer coordinates. Defaults to a 42° lens at 2.6 blocks. Use `view`, `position` or orbit angles to avoid occlusion. |
| `capture_before_after` | Give a fresh `name`, `phase:"before"` and view arguments. After making changes, pass only the original `name` and `phase:"after"`. The response contains both real frames with identical requested pose and lens. Check `same_resolution`. |

Choose one of `target` (a precise point), `block` (block center), `min` and `max` (box center), or `yaw` and `pitch` (explicit direction). Given a box alone, the camera computes a distance that fits all eight corners at the current aspect ratio. The normal margin multiplier is 1.15, adjustable from 1 to 2. An explicit `distance` overrides that fit. Set `view` to front, back, left, right, top, bottom, birdseye, front_left, front_right, rear_left or rear_right. Alternatively, specify orbit `angle` measured from south toward east and `elevation` above the horizon. Framing controls apply only when position is automatic.

Use `fov` for vertical field of view from 20° to 110°. Set `time` to `day`, `sunset`, `night` or `world`. The three previews override the client clock reading at ticks 6000, 12500 and 18000. The server's time, weather and redstone simulation remain unchanged. Use the world setting when verifying time-dependent mechanisms. Preview lighting cannot simulate a daylight detector responding to nightfall.

Example sequence for a roof review

```json
{"min":[-6,24,-4],"max":[7,35,8],"view":"front_right","time":"day","fov":48}
```

```json
{"name":"gable01","phase":"before","position":[15,35,17],"target":[0,33,4],"fov":44,"time":"sunset"}
```

```json
{"name":"gable01","phase":"after"}
```

The named before image and camera settings are saved in `data/images/before-NAME.png` and its matching JSON file. Names accept ASCII letters, digits, underscores and dashes, up to 40 characters. No overwrites. Archive old pairs before reaching 32 baselines or 128 MiB of named PNGs. Preserve important after images using the architecture review workflow.

### Multi-angle inspection

| Tool | Arguments and behavior |
| --- | --- |
| `capture_orbit` | Set `min,max` plus optional `count` (2–8), `angle`, `elevation`, `sweep` (1°–360°), `margin` or `distance`. A full revolution skips the duplicate endpoint. |
| `capture_architectural_views` | Set `min,max`. Defaults to the four exterior corners and a bird's-eye view. Pass `views` to select up to eight named orientations. |
| `inspect_interior` | Supply a clear eye position, or a room box whose lower Y is the walkable surface. The default eye height above that surface is 1.62. Set yaw, pitch and `count` (1–8). |
| `capture_walkthrough` | Supply 2–8 ordered `points`, each with a `position` and optional `target`, `block`, yaw/pitch, lens and lighting. Each unspecified heading faces the next point. The last keeps the previous direction. Set `eye_height:1.62` if points refer to feet. The result is a sequence of stills. No collision or walkability is inferred. |
| `capture_panorama` | Supply an eye position or use the current camera. Optional `yaw` sets the first direction. Four overlapping Minecraft frames are projected into a horizontal 360° cylindrical strip. Set `faces:true` to attach the source frames. Freeze the world for cleaner seams. This covers a horizon band, excluding the zenith and nadir. |

Example walkthrough

```json
{"points":[{"position":[0.5,25,9.5]},{"position":[0.5,25,4.5],"target":[2,27,3]},{"position":[0.5,25,1.5],"yaw":90,"pitch":8}],"eye_height":1.62,"time":"night"}
```

Multi-frame results use `images` and per-frame metadata in `frames`. A single capture uses `image`. The MCP host attaches PNGs within its response budget and preserves local paths. Review the returned images before choosing changes. The camera does not assign design scores. Check the building from both street height and above, inspect openings from inside, and record observed flaws and decisions with `architecture_review`.

### Live controls

| Tool | Effect |
| --- | --- |
| `set_camera_position` | Move the live eye via `position` or complete X, Y and Z fields. |
| `set_camera_rotation` | Set `yaw` and `pitch` in degrees. |
| `set_camera_fov` | Set the live vertical `fov`. |
| `focus_camera` | Aim from the current eye at a `target` or `block`. Provide `min,max` for automatic framing. Also accepts explicit positions and lighting. |
| `cinematic_camera` | Supply `min,max` to begin a smooth orbit before starting a progressive build. Set `speed` from −45 to +45 degrees per real second, default 5. Negative values reverse rotation. Zero holds a fixed shot. Set `enabled:false` to release. |
| `release_camera` | Return control to the normal Minecraft camera and restore the HUD, lens and clock. |

Live observation uses real elapsed time, even if simulation is frozen. Individual shots briefly override a live view and then return to it. Opening a menu, pressing K, revealing the HUD, leaving the world, triggering the stop latch or reaching ten minutes ends the live override. Live settings are local and temporary. They do not edit the saved FOV.

### Capture timing

The client waits for focus chunks, at least eight extracted frames, and three consecutive checks with no pending mesh queue or lighting work. Default minimum settling time is 700 ms. Set `settle_ms` from 350 to 4000 for individual frames or collections. Timeout is 12 seconds per frame. Chunk readiness cannot guarantee an unobstructed shot or a completed in-flight mesh. If a frame appears incomplete, verify the region, move closer, wait longer and retry. A collection is sequential and may show moving parts at different ticks. Freeze first for repeatable framing. Inspect the real server trace for timing.

## camera

Accepts one of three argument forms. Each returns a PNG plus `image` (absolute preview path), `source`, `width`, `height` and `pose`.

```json
{"x":1.5,"y":26.2,"z":6.0,"yaw":180,"pitch":10}
```

The original camera tool accepts X and Z from −80 to 80, Y from −5 to 135, yaw from −360 to 360 and pitch from −90 to 90. Yaw zero faces south. Positive pitch looks down. Each request temporarily moves the rendered camera without teleporting the player.

```json
{"min":[-1,24,-1],"max":[3,27,1],"view":"front","distance":7}
```

The camera looks at the center of the inclusive box. The optional center-to-eye distance is 0.1–96 blocks. The default uses the dimensions to estimate framing. Lower the distance or supply an explicit pose if the camera would exceed its bounds. Larger builds may need multiple shots. Changing field of view or window shape can change framing.

| View | Camera location | Diagram slice |
| --- | --- | --- |
| top (default) | Above | Y, descending |
| bottom | Below | Y, ascending |
| front | South | Z, descending |
| back | North | Z, ascending |
| left | West | X, ascending |
| right | East | X, descending |

```json
{"dashboard":true}
```

This captures the dashboard, opening it temporarily if needed. Close unrelated menus first. Screen changes or a disconnected lab cancel capture.

## diagram

Requires inclusive `min` and `max` in the lab, up to 32,768 cells. The view defaults to `top`. The six directions above provide orthographic projections. The additional `exploded` view separates Y levels in isometric projection.

```json
{"min":[-1,24,-1],"max":[3,27,1],"view":"top","layer":25,"highlight":[[1,25,0]],"save_as":"lamp_before"}
```

- `layer` selects an absolute coordinate along the slice axis. `exploded` uses Y. Optional `depth` includes 1–96 layers, starting at that coordinate and moving away from the eye within the selected region. Omit both for full depth.
- `transparent:true` makes support material translucent. Components at the same projected coordinate can occlude each other. Narrow the slice for hidden wiring.
- `signals` defaults to true. Color and numerals represent observed **own signal** from the server, not incoming power. A lit lamp can emit zero signal. Lit lamps have a gold tint. Wire stubs use recorded connections. Small cells omit some labels. Use `highlight` for up to 12 numbered positions within the slice. Each returned highlight includes its coordinates, exact state and power.
- Labels include W for wire, L for lever, La for lamp, R for repeater, C for comparator, O for observer, T for torch, P for piston, SP for sticky piston, H for piston head, M for moving piston and B for redstone block. A wire's signal number replaces W when signal colors are enabled.
- `save_as` stores the full region scan in `data/visuals`. Use a fresh name of 1–40 ASCII letters, digits, underscores or dashes. Up to 64 named scans are retained. Each is limited to 8 MiB. These are visual references. Use a world checkpoint for recovery.

```json
{"min":[-1,24,-1],"max":[3,27,1],"view":"exploded","transparent":true,"compare_to":"lamp_before"}
```

`compare_to` requires identical bounds. Green marks additions, red crosses mark removals and yellow marks changed states or own signal. Summaries return counts in `region_changes` and `slice_changes`. Omitted counts mean zero. The diagram does not compare inventories, entities or scheduled tick queues. Checkpoint comparisons and live inspection cover those details separately.

Previews in `data/images` rotate after 96 bridge-generated PNGs or 192 MiB. Copy important images elsewhere before running large batches. Named baselines and world checkpoints are separate. The host limits media attachments to 16 MB in aggregate.
