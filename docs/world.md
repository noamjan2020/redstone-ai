# World operations

These tools operate on the integrated server's Creative lab. Coordinates are absolute integer triples `[x,y,z]`. The working volume runs from `[-48,16,-48]` to `[47,79,47]`, inclusive. Every minimum must be less than or equal to its matching maximum. All reads and mutations use Minecraft's server thread. Use `freeze` before comparing a sequence of reads. Resume or step to allow scheduled updates.

The lab isolates your regular saves. It does not contain a physical wall around each selection. Piston pushes, dropped items, observers and dust can carry changes beyond the selected coordinates. Keep a clear margin around each circuit. Checkpoint the entire mechanism and its surroundings before an experiment.

## Read tools

| Tool | Arguments | Result |
|---|---|---|
| `scan` | `min, max, signals?` | Reads up to 32,768 cells at one tick, including air and hidden parts. Returns exact state strings in a palette, runs, dimensions, volume and tick. |
| `sample` | `positions` | Reads 1–512 positions at the same game tick. The `values` array preserves input order. Each entry gives the exact state, `power` and `bestNeighborSignal`. |
| `inspect` | `pos` | Returns one state, six neighboring states and face signals, block survival, conductivity, push reaction, scheduled updates and applicable component details. |
| `signal_paths` | `pos, maxDepth?, limit?` | Traverses candidate paths from the chosen block. Depth defaults to 16 and caps at 64. Node count defaults to 128 and caps at 256. |
| `materials` | `min, max` | Returns dimensions, non-air count, exact material frequencies by block ID and an item estimate. Multi-block parts, synthesized states and crafting ingredients can differ from the estimate. |

A scan stores runs as `[length,paletteIndex]`. X increases fastest, then Z, then Y. For zero-based flat index `i`, add the following offsets to the minimum corner.

```python
dx, dy, dz = scan["dimensions"]
offset = [i % dx, i // (dx * dz), (i // dx) % dz]
```

Set `signals` to true to read sparse `[flatIndex,power]` pairs. Omitted cells have zero own signal. The server reads the block's own emitted strength from Minecraft. This is distinct from `bestNeighborSignal`, the strongest incoming signal. A lit lamp can have zero emitted power. Read `lit` on its state. For a repeater or comparator, `facing` points toward the **input**. A west-facing repeater sends its signal east.

`inspect` reports `weakOut`, `strongOut`, `receivedByNeighbor` and `incoming` for each face. The neighbor's actual behavior also depends on its orientation and implementation. `pending` reports block and fluid ticks with remaining delay, priority and sub-tick order, plus queued block events with parameters. Updates already drained cannot be reconstructed from that queue. Container slots include item IDs, counts and stack limits. The inspector skips sealed loot tables. Moving pistons include carried state, progress and motion direction. A comparator exposes its stored output.

**Evidence and inference.** `inferredExtension` runs the vanilla piston structure resolver against the current arrangement. It predicts possible movement or destruction if the piston extends. `inferredCandidateNeighbors` highlights nearby candidates. `signal_paths.observed` contains measured block values, and `inferredEdges` references those entries by zero-based indices. Edge roles include dust, rear input, lock, analog and observed face. The traversal can overstate connections or miss quasi-connectivity, timing interactions, inactive conductors and indirect analog paths. Use controlled input tests and a trace to verify a hypothesis.

## Write tools

| Tool | Arguments | Behavior |
|---|---|---|
| `build` | `blocks, mode?, bounds?` | Takes 1–8,192 unique `{pos,state}` entries inside a bounding box of at most 32,768 cells. Validates coordinates and parses states before placement. |
| `fill` | `min, max, state, mode?` | Places one state in up to 8,192 cells. Use `minecraft:air` to clear. |
| `copy` | `min, max, dest, rotation?, mirror?, mode?` | Reads all source cells first, including air. Applies a reflection and rotation to positions and block states. Overlapping source and destination are supported. |
| `input` | `pos, on?` | Calls a vanilla lever pull or button press. A lever toggles unless given an explicit desired boolean. A button releases on its scheduled tick. A false button value is rejected. |
| `inventory` | `pos, slot, count, item?` | Writes one zero-based slot in a container. Count zero clears it. Positive counts require a permitted item and valid stack size. |

For `build` and `fill`, supply a vanilla state, such as `repeater[facing=west,delay=2]`. Omitted properties default to their vanilla values. Constructing complete replacement states avoids accidentally resetting settings. Supply only block states, never commands or NBT. The server handles neighbor updates, so a final state can differ from a requested state. Read the result with `scan` or `inspect`.

Architectural materials include stairs, slabs, doors, beds, signs, banners, walls, fences, logs, foliage, rails, chains, lanterns, potted plants, campfires, water and waterlogged blocks. The server rejects unknown IDs, mod namespaces, technical blocks, explosives, free fire, lava, portal blocks and several other hazardous states. See `WorldPlacement.RESTRICTED` for the exact exceptions. Keep water contained and allow space for falling blocks. The lab restricts explicit edits. Vanilla simulation can cross a selection boundary.

Inventory test items are stone, cobblestone, paper, redstone, stick, iron_ingot, dirt, diamond, gold_ingot, snowball and wooden_sword.

## Architecture and directional placement

| Tool | Arguments | Behavior |
|---|---|---|
| `verify_blocks` | `blocks, exact?` | Reads up to 8,192 coordinates and compares each block ID and explicitly supplied properties. Use `exact:true` to include every default property. |
| `transform_states` | `states, mirror?, rotation?` | Returns up to 8,192 state strings transformed in input order. Mirror X or Z first. Rotate clockwise by 0, 90, 180 or 270 degrees. Chest halves, door hinges and stair handedness receive explicit mirror handling. |
| `set_sign` | `pos, lines, side?, color?, glow?` | Writes up to four plain-text lines, at most 80 characters each, to a sign or hanging sign. Side defaults to front, color to black and glow to false. Read both sides with `inspect`. Keep words short to fit the actual pixel width. |
| `set_banner` | `pos, patterns` | Replaces a banner's pattern layers with up to six `{pattern,color}` objects. Use vanilla pattern names and dye colors, such as `stripe_center` and `white`. An empty array clears the pattern. |
| `decorate` | `decorations` | Places 1–64 managed decorations, validating hanging support, stand clearance and equipment IDs. Positions are air cells. |
| `decorations` | `min, max` | Returns the managed decorations anchored in this box with item IDs, rotations, variants, equipment and pose data. |
| `clear_decorations` | `min, max` | Removes only managed decoration anchors in this box. Unmanaged entities and player builds have no decoration tag and remain untouched by this operation. |

Default `mode` is `vanilla`. It runs normal update-driven placement for redstone. Choose `architecture` for connected components. The server first stages the complete neighborhood, reconciles shapes using Minecraft, then sends neighbor updates. Use regular mode for live redstone components whose activation depends on placement ordering. Both modes report measured states after synchronous updates. Fields under `validation` include the checked count, matched count, total mismatch count, first 128 mismatches and tick. A mismatch is a diagnostic. Inspect it before deciding to keep or undo the batch. Step the simulation and call `verify_blocks` again to catch delayed changes.

Only `build` in architecture mode synthesizes absent mates for doors, beds, double plants and explicitly paired chests. Each generated mate counts toward the 8,192 limit. Set `bounds` to a `{min,max}` object to confine all requested and generated cells. A missing mate can only occupy air or its matching state. Use `half=lower` for doors and `part=foot` for beds. A bed faces its head. A left chest faces the player and places its companion on its clockwise side. Keep full pairs inside a copy selection. Treat `fill` as repetition of one literal block state.

```json
{
  "mode":"architecture",
  "bounds":{"min":[3,28,9],"max":[9,31,13]},
  "blocks":[
    {"pos":[3,28,9],"state":"oak_planks"},
    {"pos":[3,29,9],"state":"oak_door[facing=east,half=lower,hinge=left]"},
    {"pos":[6,28,11],"state":"stone_brick_stairs[half=bottom,facing=west]"}
  ]
}
```

For frames and paintings, give the air cell immediately in front of the supporting wall and set `facing` away from it. Frame rotations are integers from 0 to 7 in eighth turns. Paintings default to the `kebab` variant. Provide clearance for the entire canvas. Armor stands use a floor-supported position and yaw in degrees. Each pose vector specifies X, Y and Z joint rotations in degrees. Supported keys are `head`, `body`, `leftArm`, `rightArm`, `leftLeg` and `rightLeg`. Equipment slots are `head`, `chest`, `legs`, `feet`, `mainhand` and `offhand`. The tool accepts plain vanilla item IDs. It does not accept arbitrary components, commands or entity NBT.

```json
{
  "decorations":[
    {"kind":"glow_item_frame","pos":[8,30,10],"facing":"south","item":"compass","rotation":3},
    {"kind":"painting","pos":[9,30,10],"facing":"south","variant":"kebab"},
    {"kind":"armor_stand","pos":[7,29,12],"yaw":135,"arms":true,"base":false,
     "pose":{"head":[12,-18,0],"leftArm":[-50,18,8]},
     "equipment":{"chest":"iron_chestplate","mainhand":"spyglass"}}
  ]
}
```

`copy` in architecture mode reads both sides of signs, banner pattern layers and Redstone AI decoration anchors before writing. Source anchors replace managed destination anchors. Use a checkpoint to preserve an occupied target. Painted artwork itself remains the original Minecraft variant. The transform moves the hanging surface. Copying a room preserves display items and pose data but omits chest contents, custom item metadata and unmanaged decorations.

### Small test circuit

On an empty section of the lab, freeze and checkpoint a box from `[16,57,11]` through `[30,65,20]`. Use the following `build` arguments.

```json
{
  "blocks": [
    {"pos":[20,60,16],"state":"stone"},
    {"pos":[21,60,16],"state":"stone"},
    {"pos":[22,60,16],"state":"stone"},
    {"pos":[23,60,16],"state":"stone"},
    {"pos":[20,61,16],"state":"lever[face=floor,facing=north]"},
    {"pos":[21,61,16],"state":"redstone_wire"},
    {"pos":[22,61,16],"state":"repeater[facing=west,delay=2]"},
    {"pos":[23,61,16],"state":"redstone_lamp"}
  ]
}
```

Call `input` with `{"pos":[20,61,16],"on":true}`. Inspect the repeater's pending queue. Step one game tick at a time and read `lit` on the lamp. Restore the starting checkpoint when done.

## Snapshots, history and interchange

| Tool | Arguments | Behavior |
|---|---|---|
| `checkpoint` | `name, min, max, overwrite?` | Saves up to 32,768 cells, including block entities, managed decorations, scheduled block and fluid ticks, and queued block events. |
| `checkpoints` | none | Lists persistent checkpoint names from `data/checkpoints`. |
| `restore` | `name` | Restores the original coordinates with a bounded undo entry. Pending ticks are rescheduled with their saved delays and relative order. |
| `compare` | `name` | Counts differences against the live box and returns the first 512 block or block-entity changes. `pendingChanged` compares the ordered pending payloads and delays. `decorationsChanged` reports differences in managed decorations. |
| `drop_checkpoint` | `name` | Removes a temporary checkpoint whose name begins with `tmp_`. Reserve that prefix for disposable experiments. |
| `undo` | none | Reverts the latest bounded edit, inventory change or restore. |
| `redo` | none | Reapplies a previously undone area. A new edit clears redo. |
| `export_structure` | `name, min, max, overwrite?` | Writes a compressed vanilla Java structure file under `data/structures/<name>.nbt`. |
| `import_structure` | `name, dest, rotation?, mirror?, mode?` | Imports one vanilla palette and up to 8,192 cells from the same directory. No entities. Embedded block-entity NBT is discarded. |

A name contains 1–64 ASCII letters, digits, underscores or hyphens. Omit the extension and directory. Windows device names are rejected. Saves require a new name unless `overwrite` is explicitly true. Each folder holds at most 128 files. Archives are limited to 4 MiB compressed and 12 MiB of decoded NBT. Internal snapshots support up to 256 managed decorations, 1,024 block entities and 16,384 pending updates. Keep internal `.rai` checkpoints private and use them only with the same Minecraft release and registry set.

For `copy` and `import_structure`, `dest` is the minimum corner after the transform. Set `mirror` to `none`, `x` or `z`. Reflection precedes clockwise rotation by 0, 90, 180 or 270 degrees viewed from above. NBT transfers use block states only. Inventory, entities, ongoing piston motion and pending ticks require separate handling. Local architecture copies also transfer supported decoration and text data. This format does not read Litematica or Sponge schematic files.

Undo and redo are in-memory and reset on reload. Each stack stores at most 12 entries with a 16 MiB target. Ordinary builds also capture up to two nearby cells of margin when the volume limit permits. Restores operate on the exact checkpoint box. Live input activation and natural tick effects do not create undo entries. None of these tools rewind the global clock, random state, dropped items, unmanaged entities, or effects outside the saved box. For reproducible tests, start with settled circuits and enough margin.

## Live tests

`python -B tests/rotation.py` reserves the empty site from `[12,27,14]` to `[42,38,44]`. It builds the Compass Lodge study and three quarter-turn copies, checks each block with an independent coordinate and property transform, and verifies managed decorations and text after restoring a snapshot. Use `python -B tests/rotation.py --verify` to check an existing study without rebuilding. This test intentionally leaves the four furnished rooms for visual review. The smoke fixtures use a different elevation and can run while these rooms are in place. Preserve any later changes before restoring the original `CompassLodgeSite` checkpoint. The installed demonstration also keeps `CompassLodgeFour` from the first visual inspection and `CompassLodgeFinal` after adding lettering to the room-facing sides of the hanging signs. New runs include double-sided lettering from the start.

Run `python -B tests/world_smoke.py` only while the isolated lab is active. The test refuses to build if the fixture area from `[16,57,11]` through `[41,73,38]` contains non-air blocks. It exercises a 2,048-cell batch, copying, NBT transfer, input timing, inventory, pending updates and restoration. It temporarily changes the simulation freeze state and advances the world clock. Use a quiet lab with no other experiments running.
