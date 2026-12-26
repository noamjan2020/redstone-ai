# Procedural building and live jobs

These tools extend the existing Creative lab. The Python compiler resolves geometry, deduplicates coordinates and caches bounded reads within one request. Minecraft parses the states, transforms orientation, places the blocks, reconciles neighbors and reports final states. The compiler does not simulate block behavior.

## Start with the site

Use `site_survey` on the available terrain. For a significant project record `architecture_plan`, then pass its integer `plan_id` to `construct` for traceability. Use a separate recipe for each design iteration. Start with a silhouette, inspect the rendered result, then submit the next layer of detail. Preserve working mechanisms with named checkpoints before changing nearby blocks.

Call `builder_guide {}` for the shapes and a minimal example. Send this preview to `construct` on an empty site.

```json
{
  "objective": "Stone arcade with a timber cornice",
  "min": [-15,30,-7], "max": [15,43,7],
  "mode": "quality", "preview": true, "seed": 97,
  "components": {
    "cap": [
      {"pos":[0,0,0],"state":"spruce_log[axis=x]"},
      {"pos":[1,0,0],"state":"spruce_log[axis=x]"},
      {"pos":[2,0,0],"state":"spruce_log[axis=x]"}
    ]
  },
  "operations": [
    {"shape":"box","min":[-14,30,-5],"max":[14,30,5],"state":"smooth_stone"},
    {"shape":"arch","min":[-13,31,4],"max":[-5,37,4],
     "palette":["stone_bricks",{"state":"mossy_stone_bricks","weight":0.18}],
     "texture":"weighted","repeat":{"count":3,"offset":[9,0,0]},"symmetry":"z"},
    {"shape":"component","name":"cap","pos":[-13,38,4],
     "repeat":{"count":9,"offset":[3,0,0]},"symmetry":"z"},
    {"shape":"roof","axis":"x","min":[-14,39,-5],"max":[14,43,5],
     "state":"dark_oak_planks","profile":"gable"}
  ]
}
```

Inspect the material counts and conflicts. The preview checks the compiled recipe and existing cells. Placement, survival, synthesized partners and neighbor effects require actual construction. Remove `preview` or set it to false to build. Keep `overwrite` false unless the selected site and changes are authorized. A preview is a live read and the real job performs its own preflight.

## Tool contracts

| Tool | Request and result |
| --- | --- |
| `builder_guide` | No arguments. Returns shape requirements, modes, modifiers and an example offline. |
| `construct` | Required inclusive `min`, `max` and ordered `operations`. Optional fields appear below. Returns a preview or job with an integer `id`, `stage`, counts, review guidance and any error. |
| `build_status` | Provide `id` for a full job including mismatches and checkpoint tiles. Omit it for recent summaries, optionally with `limit` 1–32. The default is 8. |
| `build_control` | Provide `id` and `action` of `pause`, `resume`, `cancel` or `speed`. Supply `speed` for a rate change. Control requests use the job database from any local bridge window. Confirm the resulting stage with `build_status`. |
| `build_history` | Provide `id` and `action` of `recipe`, `undo`, `redo`, `recover` or `forget`. Recovery and permanent deletion require `confirm:true`. A recipe contains the original operation list and component definitions. |

### Construction settings

* All positions are absolute integer `[x,y,z]` triples in the lab from `[-48,16,-48]` to `[47,79,47]`. The only relative positions are component offsets and repeat translations. An authorized top-level box constrains explicit and automatically synthesized placements. Include support, moving parts and a clear margin. Neighbor reactions, fluid flow and entity movement can extend beyond a selection.
* Up to 2048 operations are evaluated in order. A later operation at the same position wins. A later copy, replacement or terrain operation sees earlier planned states. The compiler edits only cells whose ID or requested property differs. `overwrite:false` protects existing non-air cells and rejects a conflicting job before placement. Use `overwrite:true` for intentional replacements, clearing or terrain smoothing.
* Optional `objective` labels the job. `plan_id` links to a recorded design by convention. `seed` is a signed 32-bit integer, default 0. Both job and operation seeds are supported.
* `limit` caps planned coordinates, including explicit air. The default is 65,536, maximum 200,000. Minecraft may add required door, bed, chest or plant partners. The compiler also bounds work for repeated or overlapping shapes. The independent `batchSize` limit is 1–2048 edits per server request.
* The builder freezes vanilla simulation for stable editing. Rendering and observation remain available. `settleTicks` explicitly advances 0–20 game ticks before validation and affects the entire loaded lab. It defaults to 0. Resume simulation separately after inspection.
* `strict:true` rolls the job back on validation mismatches. The default keeps a mismatched design in `needs_review` with up to 16 examples for inspection. `timeoutSeconds` defaults to 1800 and allows 5–7200. The deadline includes pauses and is checked between operations. An in-flight request or rollback can take longer.
* Set `background:true` to return as soon as the job is registered. Live mode does this by default. A synchronous request also returns the running job after 25 seconds. Keep the originating MCP process open until the worker completes.

### Modes and review

| Mode | Execution | Review workflow |
| --- | --- | --- |
| `fast` | Up to 1536 per batch. Verify direct edits. | Frame the exterior, then inspect mismatches. |
| `quality` | Default. Up to 1024 per batch. Verify all requested positions including previously matching cells. | Compare opposite views, walk interior routes, check landscaping and lighting, then capture revisions. |
| `master` | Up to 640 per batch. Check all requested positions and preserve job history. | Experiment with alternative silhouettes. Compare identical angles, orbit, inspect joints and each floor, then review night lighting and test nearby mechanisms. |
| `live` | Pace construction at `speed` 1–4096 blocks per second, default 64. Bound each batch to roughly one eighth of a second, at least one cell. Verify all requested positions. | Start `cinematic_camera` with the site bounds in visual mode. Watch, adjust speed, pause or cancel. Use `release_camera` afterward. |

These are target rates. World latency, support ordering and automatic partners affect actual throughput. For example, to change a live job's pace use `{"id":12,"action":"speed","speed":160}` with `build_control`. A pause becomes visible as `paused` at a safe boundary during placement. Use `resume` as a **build_control action** to continue that job. The separate top-level `resume` tool unfreezes simulation.

Mode-specific review steps are instructions for the acting AI. Construction does not invent visual assessments or generate screenshots automatically. Use `capture_architectural_views`, `capture_orbit`, `inspect_interior` and `capture_before_after`, inspect the actual images and record the evidence with `architecture_review`. Use `architecture_check` for measurements and `replay_test` for mechanisms.

## Recipe language

Use `state` with a vanilla block ID or complete settings such as `oak_stairs[facing=north,half=top]`. Use a `palette` instead for spatial variation. Except for the defaults below, primitives require a state or palette. All boxes include both corners.

| Shape | Required geometry | Options and behavior |
| --- | --- | --- |
| `block`, `blocks` | `pos` or `blocks:[{pos,state}]` | Override an individual detail or place up to 8192 explicit states per operation. |
| `box`, `fill` | `min,max` | Solid by default. `hollow:true` draws only the shell. `thickness` defaults to 1. |
| `hollow` | `min,max` | Clear the interior, retaining the outer `thickness` layers. |
| `replace` | `min,max,match` | Change only blocks matching the given ID and any explicitly listed properties. |
| `line`, `bezier` | `points` | Straight or diagonal polyline through 2–128 points. A Bézier curve uses three or four controls. `width` and downward `depth` each allow 1–32. |
| `polygon` | `points` | Three or more XZ vertices at the same Y. Scanline fill or `hollow:true` perimeter, extruded upward by `height` 1–64. |
| `circle`, `ellipse` | `min,max` | Fill or draw a ring with `hollow:true`. The normal `axis` defaults to Y. The plane sits at that axis's minimum. A circle needs equal diameters. |
| `sphere`, `dome`, `organic` | `min,max` | Full sphere with equal diameters, upper ellipsoidal dome from its base, or noise-shaped mass. Use `hollow` and `thickness` to form shells. |
| `cylinder`, `cone` | `min,max` | Elliptical vertical solid or open-ended radial shell with `hollow:true`. |
| `arch`, `vault`, `roof` | `min,max` | Arch across X extruded in Z by default. Set `axis:"x"` to span Z instead. Choose a thin arch, a deeper vault or roof. Use `profile:"round"` or `"gable"`, plus `thickness`. Roof stair blocks without explicit facing slope toward the ridge. |
| `spiral` | `min,max` | One-block-wide rectangular spiral on the perimeter of at least 3×3. Stair facing follows ascent. Optional `core` for a central post and `reverse:true` for opposite handedness. |
| `terrain`, `cliff` | `min,max` | Seeded elevation field or steep stepped escarpment. Terrain defaults to grass over dirt, with `under` controlling substrate. Cliff defaults to stone, rising along X or `axis:"z"`. `reverse` swaps sides. |
| `smooth` | `min,max` | Smooth the current top occupied cells with 1–12 `passes`. Specify surface and `under` materials. Select bare terrain only. The height calculation includes structures and trees. |
| `tree`, `vegetation` | `min,max` | A branched tree requires at least 3×4×3. Defaults to oak logs and persistent leaves. Supply `leaves` to change the crown. Vegetation distributes short grass or chosen materials over the highest surfaces using `density` from 0 to 1. Include ground in the vegetation box. |
| `path`, `river`, `waterfall` | `points` | Horizontal brush along a 3D polyline or `curve:true` Bézier course. Use `width`, `depth` and optional `under` lining. Defaults are gravel for paths and water for channels or descending falls. Build banks and a catch basin before letting fluids run. |
| `copy`, `scale` | `min,max,dest` | Read up to 65,536 source cells. Destination is the transformed minimum corner. `scale` needs an integer factor 1–8. Skip air unless `includeAir:true`. |
| `component` | `name,pos` | Stamp a named module from the top-level `components` object using nonnegative block offsets. Reuse in another request with `build_history` and its `recipe` action, or save built details with `catalog_detail`. |

### Materials and transforms

* `palette` supports 1–64 strings or weighted entries such as `{"state":"tuff","weight":2}`. The default `texture:"weighted"` uses seeded coordinate variation. `"noise"` gives continuous patches, `"gradient"` transitions along `gradientAxis` (default Y), and `"pattern"` repeats the palette in order. `period` sets noise scale or band width. `dither` adds 0–1 of gradient variation.
* Any operation may add `repeat:{"count":4,"offset":[4,0,0]}` with 1–128 repetitions including the original. `symmetry:"x"`, `"z"` or `"both"` reflects about the full authorized region before repeating. Source cells win at overlap.
* Copy, scale and component shapes accept `mirror` of `"none"`, `"x"` or `"z"` followed by clockwise `rotation` of 0, 90, 180 or 270. The mod transforms state orientation and handedness. The recipe copies states only. Inventory contents, written signs and decorative entities need separate handling.
* Integer enlargement replicates structural cells. Default `detail:true` keeps recognized stairs, attachments and functional partners at native size near their scaled anchor. `detail:false` replicates every voxel. Enlarging a room does not solve accessibility, stair clearance or moving mechanism timing. Check these separately.

## Recovery and operating limits

The cross-process writer lock covers preflight through the final archive. A build reads only required tiles and caches each within the recipe. It stores before and after checkpoints under unique `tmp_raib_` names. These names are reserved for history even across restarts. The recovery area surrounds the edited extent by up to two cells inside the authorized box. Each checkpoint covers at most 32³ blocks. The builder reserves eight of the lab's 128 available checkpoint slots for other work. Job recipes and control state live in `data/builder.sqlite3`, limited to 16,384 pages, typically 64 MiB.

A running job progresses through `planning`, `saving`, `building`, `checking` and `archiving`. The stage `complete` refers to checked block placement. `unchanged` means no explicit edit was needed. `needs_review` retains mismatches. Failed or cancelled jobs attempt automatic rollback. An emergency stop or lost connection can leave `recovery_required` or a stale running stage.

* For full-job undo or redo, use `build_history`. It compares the current area with the expected snapshot and refuses to erase later changes. The older `undo` and `redo` tools still act on individual server edits.
* On interruption, check the original worker is gone, restore lab access, inspect the saved region and resolve any emergency stop. Use `build_history` with `{"id":12,"action":"recover","confirm":true}` only when reverting that region is appropriate. Keep the snapshots until comparison succeeds.
* A completed job's `forget` action with `confirm:true` permanently removes its recipe and builder-owned recovery points. It leaves current game blocks in place. Preserve preferred designs under independent named checkpoints first.

Run `python -B -m unittest tests.test_builder -v` for offline geometry and control tests. The opt-in `python -B -m tests.construction` uses an open Minecraft lab, checks the empty bay from `[-40,56,-40]` to `[-10,79,-10]`, exercises construction and history, tests live controls, then restores and compares the bay.
