# MCP tool reference

The bridge declares 76 tools. Required fields appear in bold. See [the JSON schemas](tools.json) for nested fields, types and ranges.

| Tool | Arguments | Purpose |
| --- | --- | --- |
| `lab_open` | mode | Connect to the running Redstone AI lab. The player launches the Fabric profile and chooses the mode. |
| `lab_close` | None | After player approval, save and shut down only the Redstone AI lab. Transient undo history and traces are lost. |
| `status` | None | Check lab, active world, game tick, test lock, debugging, operation and stop latch. |
| `freeze` | None | Freeze vanilla simulation. Players can still move. |
| `resume` | None | Resume real time in the isolated world. |
| `step` | **ticks** | Advance frozen simulation by exactly 1..200 game ticks. Multiple ticks run at up to 100 TPS. Breakpoints may interrupt. |
| `stop` | None | Emergency stop. Cancel stepping and latch against further work until manual reset. |
| `reload` | None | Save and reopen the isolated world. Drops transient undo and recording. Waits for a new integrated server. |
| `progress` | **objective**, operation, attempt, passed, failed, progress | Show a new objective and operation in the dashboard. |
| `trace_start` | **min**, **max**, positions, minPulse, maxTicks | Start bounded block, neighbor, scheduled tick and piston logging in a box. Optional probes sample each game tick. New session clears the previous one. |
| `trace_read` | after, limit | Read ordered observations and separately marked timing hypotheses. Default is most recent page. Pass after sequence number for forward paging. |
| `trace_stop` | None | Stop recording, retaining the current timeline. |
| `breakpoint` | pos, kind, equals | Replace the active trace breakpoint. Match state changes or sampled outgoing power changes at a probe. With no pos, clear it. |
| `scan` | **min**, **max**, signals | Read an inclusive 3D box of up to 32768 cells, including air and hidden wiring. Decode runs [length,paletteIndex] with X fastest, then Z then Y. Optional signals are [zeroBasedFlatIndex,positiveOwnSignal] at the same tick. |
| `signal_paths` | **pos**, maxDepth, limit | Trace candidate downstream paths from one position. observed lists live block states. inferredEdges reference node indices and never establish causal proof. |
| `inspect` | **pos** | Inspect one block's full state, six faces and strengths, scheduled updates, inventory, comparator output, moving piston data and inferred piston obstruction or dependencies. |
| `sample` | **positions** | Read 1..512 positions in order at one game tick. Each value has state, power (own signal) and bestNeighborSignal (incoming). |
| `materials` | **min**, **max** | Count non-air blocks and estimate placement items with dimensions for an inclusive box of up to 32768 cells. |
| `build` | **blocks**, mode, bounds | Set 1..8192 unique positions inside a 32768-cell bounding box. Supply full block states to configure orientation and settings or minecraft:air to remove. Use mode=architecture for shape reconciliation and automatic paired halves. Optional bounds constrain both explicit and synthesized positions. Inspect validation. |
| `verify_blocks` | **blocks**, exact | Compare up to 8192 positions with their final block and specified properties. Use exact=true to also compare all default properties. Recheck after stepping ticks. |
| `transform_states` | **states**, rotation, mirror | Use vanilla geometry and handedness corrections to mirror, then rotate a list of states clockwise. Returns the transformed states in input order. |
| `set_sign` | **pos**, **lines**, side, color, glow | Write up to four plain text lines on one side of a sign or hanging sign. Set a Minecraft dye color and optional glowing text. Inspect to read both sides. |
| `set_banner` | **pos**, **patterns** | Replace the patterns on a banner. Layers are ordered from bottom to top. |
| `decorate` | **decorations** | Place up to 64 managed paintings, item frames or posed armor stands. Use the air cell in front of the support and face away from it. Frame rotation uses eighth turns. Stand pose triples use degrees. Vanilla item IDs only. |
| `decorations` | **min**, **max** | Read only Redstone AI decorations anchored within this region, including poses and item rotations. |
| `clear_decorations` | **min**, **max** | Remove only Redstone AI decorations anchored within this region. Undo is available. |
| `fill` | **min**, **max**, **state**, mode | Set an inclusive box of up to 8192 cells. Use minecraft:air to clear. |
| `copy` | **min**, **max**, **dest**, mode, rotation, mirror | Copy up to 8192 cells including air. Architecture mode also copies sign text, banner patterns and managed decorations. Inventories stay behind. Mirror the named axis then rotate clockwise. dest is the transformed minimum corner. |
| `input` | **pos**, on | Pull a lever (toggle by default or set on) or press a button (on=true). Vanilla controls button release. During testing only declared external inputs are allowed. |
| `inventory` | **pos**, **slot**, item, **count** | Set one container slot for a comparator test. count=0 clears the slot. Positive counts require a listed item and a valid stack size. |
| `checkpoint` | **min**, **max**, **name**, overwrite | Save up to 32768 cells at their current coordinates, with block entities, scheduled ticks and queued block events. Use a margin around the entire circuit. Choose a fresh name to preserve prior work. |
| `checkpoints` | None | List persistent checkpoint names in this lab. |
| `restore` | **name** | Restore a named checkpoint to its original box. Does not rewind the world clock, unmanaged entities or mechanisms outside the box. |
| `compare` | **name** | Compare a checkpoint with its live box, including block entity changes, pending update changes and the first 512 changed coordinates. |
| `drop_checkpoint` | **name** | Discard one temporary checkpoint. Only tmp_ names are accepted. |
| `undo` | None | Restore the previous bounded edit area. Up to 12 entries in this session. Does not rewind distant effects, simulation time or player actions. |
| `redo` | None | Reapply an undone area if available. A new edit clears redo. |
| `export_structure` | **min**, **max**, **name**, overwrite | Export up to 8192 cells to data/structures/<name>.nbt in vanilla structure format. States only. Use a checkpoint to preserve inventories and ticks. |
| `import_structure` | **name**, **dest**, mode, rotation, mirror | Read a local vanilla .nbt structure from data/structures, one palette and up to 8192 cells. Discards block entity data. Mirror before clockwise rotation. dest is the transformed minimum corner. |
| `run_test` | **objective**, **scenario** | Snapshot the selected box and test the circuit in Minecraft. Inputs precede samples at each tick 0..ticks. Check through is inclusive. Match block ID, exact state, string properties, power or bestNeighborSignal. Optional reload before each trial. Restores the box and leaves the game frozen. |
| `replay_test` | **id** | Repeat a stored scenario on the current machine at its original coordinates. For regression after repairs. Leaves the game frozen. |
| `optimize` | **objective**, **scenario**, variants, tune, attempts, metric, apply | Benchmark the current circuit and independent candidate patches. Tune up to three repeater delays automatically. attempts includes baseline. apply=false keeps original. Only an all-pass winner may be applied. Leaves game frozen. |
| `memory_search` | query, verified, kind, version, limit, before | Search local test results and reusable components, newest first. Includes pending recoveries. Works offline. |
| `memory_get` | **id**, section, offset, limit | Read one local record. Large sections are paged. Trace rows are [trial,tick,probeIndex,sample] for the initial frame and later changes only. Works offline. |
| `remember_component` | **objective**, **min**, **max** | Store a reusable, unverified block-state blueprint for a selected box. No inventory data or pending ticks. |
| `reuse_design` | **id**, dest, replace | Copy a recorded blueprint into the lab at dest (default original min). Skips air unless replace=true. Max 8192 edits. Block states only. Run tests again after building. |
| `recover_experiment` | **token** | Restore the original checkpoint of an interrupted experiment. Uses the recovery token shown by memory_search. Overwrites its saved box and freezes. |
| `camera` | min, max, dashboard, view, distance, x, z, y, yaw, pitch | Capture an actual lab framebuffer PNG. Choose dashboard:true, an explicit x,y,z,yaw,pitch pose in degrees, or min,max,view with optional distance from box center. No player movement. Positive pitch looks down. Close any menu first. |
| `diagram` | **min**, **max**, view, layer, depth, transparent, signals, highlight, save_as, compare_to | Render a scan as an orthographic layer, transparent cutaway or exploded isometric view. Numbers/colors show own signal. Optional layer is an absolute Y (top/bottom), Z (front/back) or X (left/right). Highlight positions, save a named baseline or compare it with the same bounds. |
| `capture_view` | position, x, y, z, yaw, pitch, target, block, min, max, fov, time, hide_player, settle_ms, angle, elevation, distance, margin, view | Return a Minecraft PNG. Supply position [x,y,z] and target (continuous XYZ), block (integer center), or yaw and pitch. Supply only min/max to frame a structure. Optional view, fov (vertical degrees), time (day, sunset, night, world). Empty takes the current camera. |
| `capture_orbit` | **min**, **max**, fov, time, hide_player, settle_ms, angle, elevation, distance, margin, count, sweep | Return evenly spaced real views around an inclusive box. Angle 0 is south, 90 east. Default four exposures at 20 degrees elevation. |
| `capture_architectural_views` | **min**, **max**, fov, time, hide_player, settle_ms, margin, views | Automatically frame the chosen architectural views, including obliques and birdseye. Default four exterior corners and one elevated shot. |
| `capture_closeup` | **block**, position, x, y, z, fov, time, hide_player, settle_ms, angle, elevation, distance, margin, view | Frame a specific block center with a detail lens. Optional camera position or angle, elevation and distance. Check occlusion by moving the viewpoint. |
| `inspect_interior` | min, max, position, x, y, z, yaw, pitch, fov, time, hide_player, settle_ms, eye_height, count | Capture a sequence of first-person room views. Set eye position or room min/max (min Y is the walkable floor surface). Default four horizontal directions. |
| `capture_walkthrough` | fov, time, hide_player, settle_ms, **points**, eye_height | Capture ordered first-person camera stops. Each specifies position and optional target, block, or yaw/pitch. Missing rotations face the next point. Set eye_height=1.62 for foot coordinates. |
| `capture_panorama` | position, x, y, z, yaw, time, hide_player, settle_ms, faces | Capture four overlapping Minecraft views and reproject them into a 360-degree cylindrical panorama. Include individual frames with faces=true. Keep the world frozen for best seams. |
| `capture_before_after` | position, x, y, z, yaw, pitch, target, block, min, max, fov, time, hide_player, settle_ms, angle, elevation, distance, margin, view, **phase**, **name** | phase before saves a uniquely named real screenshot using capture_view arguments. phase after reuses its exact camera settings and returns both images for visual comparison. |
| `set_camera_position` | position, x, y, z | Move the live inspection camera without teleporting the player. Supply position or individual x, y, z. Release with release_camera. |
| `set_camera_rotation` | **yaw**, **pitch** | Set live view direction, in Minecraft degrees. Positive pitch looks down. |
| `set_camera_fov` | **fov** | Set the live vertical field of view without editing game options. |
| `focus_camera` | position, x, y, z, yaw, pitch, target, block, min, max, fov, time, hide_player, settle_ms, angle, elevation, distance, margin, view | Aim a live camera at a block, continuous target or structure bounds. For a single target, omit position and framing controls to aim from the current eye. |
| `cinematic_camera` | min, max, fov, time, hide_player, settle_ms, angle, elevation, distance, margin, enabled, speed | Start a smooth live orbit while the builder works. Supply min/max and optional speed in degrees per real second. Use enabled=false or release_camera to stop. |
| `release_camera` | None | Release live camera, FOV, HUD and lighting overrides. Opening the dashboard also releases them. |
| `site_survey` | **min**, **max** | Inspect live terrain height, material mix, occupancy, facade setbacks and possible isolated blocks. Use inclusive bounds up to 32768 cells. |
| `architecture_plan` | **min**, **max**, **objective**, **style**, mode, palette, decisions, weights, references | Record an objective and live site survey before building. Select a style, custom palette, review weights and mode. Add decisions for layout, roof, accessibility, landscape and lighting. |
| `architecture_check` | **plan_id**, start, end, probes, expected | Measure a plan's current geometry and checklist, compare expected state subsets, probe real lighting and optionally check a conservative walk between feet positions. |
| `light_samples` | **positions** | Return block and sky light from the loaded level, without changing time. Use foot or head spaces. |
| `reference_study` | **files**, compare | Return local reference images to vision, extract color and edge distribution, suggest materials. Optional comparison to a captured view. Put references in data/references. |
| `architecture_review` | **plan_id**, **stage**, **images**, **observations**, corrections, findings, checkpoint, preferred, related_test | After looking at the real renders, record strengths, flaws and corrections. Attach image basenames, measurements and optional checkpoint. No inferred aesthetic pass. |
| `catalog_detail` | min, max, plan_id, **category**, **title**, **notes**, images | Save a technique, preference, failure, correction or finished build. With bounds, also saves a reusable state blueprint for reuse_design. |
| `architecture_memory` | id, plan_id, query, category, limit, images | Search plans, reviews, preferences and reusable details. Give id to retrieve full record with optional original images. |
| `builder_guide` | None | List procedural shapes, required parameters, palettes, modes and examples. Offline. |
| `construct` | **min**, **max**, **operations**, objective, components, mode, seed, overwrite, preview, speed, background, limit, batchSize, timeoutSeconds, settleTicks, strict, plan_id | Construct a bounded recipe in the lab. Choose a style plan before major work. Call builder_guide for shapes. preview=true reads without edits. overwrite=false protects occupied cells. Uses tiled recovery snapshots and leaves simulation frozen. Live mode returns a job id for build_status. Quality and master modes require visual review after construction. |
| `build_status` | id, limit | Read one construction job by id or list recent jobs, progress and inspection guidance. |
| `build_control` | **id**, **action**, speed | Pause, resume, cancel with rollback, or adjust live speed in blocks per second. Requests take effect at the next safe batch boundary. Confirm via build_status. |
| `build_history` | **id**, **action**, confirm | Undo or redo a complete job after checking for later edits, retrieve its recipe, or recover a stopped job. confirm=true required to recover or permanently forget job snapshots. |
