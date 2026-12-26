# Building with visual feedback

Codex supplies design judgment. The local bridge supplies Minecraft interaction, job control, measurements, image attachments and memory. The game contains no separately loaded language or vision model. A client with image support can inspect original frames returned in MCP content. A client without image support must open the local PNGs in an image-capable tool.

Enable image access explicitly before sending captures or reference images. See [Setup](INSTALL.md) for privacy and restart instructions.

## Plan

Call `site_survey` with inclusive min and max. Check blocks, material frequency, heights and isolated cells. Use `decorations` to detect managed entities separately. Use `scan` on the footprint or slice it into smaller boxes for detail. A fresh lab is empty. Do not assume that an existing work area is free.

Use `architecture_plan` to record an objective, site, style, review priorities and detailed decisions. This sample lies above the existing exhibits. It is still necessary to check the live site.

```json
{
  "min":[-36,55,-35],"max":[-10,77,-9],
  "objective":"An astronomer's winter reading room with one warm window",
  "mode":"master","style":"Gothic",
  "weights":{"silhouette":5,"lighting":5,"interior":4,"landscape":2},
  "decisions":{
    "silhouette":"Pair a short stone reading hall with an off-center lantern.",
    "access":"Approach from the south, reserve two clear blocks above each stair.",
    "interior":"Place the desk below a single rose window and shield the stair."
  }
}
```

Retain the returned plan_id. Modes determine the suggested inspections. Fast calls for an outline and lead angle. Quality adds multiple corners, room views and revision. Master adds alternate massing, orbit, close details, night comparisons and regression. Live adds a cinematic observation pass with speed and pause controls. Pass the same mode and plan_id to `construct` for progressive jobs. Alternatively use architecture-mode `build` for controlled block specifications. The available presets are medieval, fantasy, modern, futuristic, cyberpunk, Japanese, Gothic, Victorian, industrial, steampunk, brutalist, ancient and organic fantasy. A custom style accepts explicit decisions and a palette.

## Study a reference

Put up to six user-supplied PNG, JPEG or WebP files in `data/references`. Use short plain filenames, at most 12 MB and 20 megapixels per file. Call `reference_study {"files":["front.png","side.jpg"]}`. The response attaches the images and estimates six color shares, candidate materials, luminance, aspect and a 3×3 edge distribution. Use the actual images to identify proportion, negative space, construction, style, roof pitch, recesses and lighting. Choose an original layout. List reference filenames when creating the plan.

Capture the same angles after a rough build. Add `"compare":"camera-…png"` using the real basename in data/images. Measure changes and inspect the render beside the originals. A lower edge or brightness difference alone cannot establish a better design. Material suggestions use a small approximate swatch table. There is no automatic reconstruction of hidden dimensions or direct photo-to-world conversion.

## Build, inspect and save

1. Give the design a unique checkpoint and create a rough silhouette. Preview procedural work with `construct` before placing it. Keep a margin around mechanisms and moving parts.
2. Switch to visual mode. Frame opposing views, then use matching `capture_before_after` poses. Check the sky outline, approach, eaves and roof valleys before placing clutter. Read the actual images. Repeat after adding depth, furnishing, lights and terrain. Walk both floors at 1.62 blocks above the walking surface. Use detail shots to inspect supports, signs and hinges.
3. Use `architecture_check` with plan_id. Optional expected block rows verify requested states. The probes field samples block and sky light. Use `light_samples` with positions for a separate measurement. Start and end arguments refer to feet. The route estimate uses two clear air cells over non-liquid support with single-block height changes. It can reject doors or carpets and accept partial supports. Check access in the game.
4. Evaluate silhouette, proportions, depth, palette, detail, interior, landscape, lighting, originality, function and placement using the matching rubric keys in tools.json. Weights 0–5 determine review order. Optional findings can record one judgment per category. Geometry counts are descriptive. A floating star may be intentional. A lamp can look attractive and still fail the circuit.
5. Save a distinct checkpoint for each promising version. Use `architecture_review` with plan_id, stage, actual screenshot basenames, observations, corrections and checkpoint. Set preferred true for a retained selection. Multiple preferred versions can coexist. Prefer the latest verified one if continuing the same design. Add related_test to link an experiment. A redstone mechanism requires another live test after surrounding decoration.
6. Call `catalog_detail` with category, title, notes, optional images and plan_id. Give min and max to save a reusable state blueprint. Use `architecture_memory` with a category, query or plan_id to search, then id and images true to recall a review. Use `reuse_design` with the blueprint_id as its id. Handle block entities, managed decor and redstone timing separately.

Plans, corrections, preferences and experiments stay in the local SQLite database. Reviewed PNGs are retained by content hash in data/gallery up to 256 MiB. Transient images rotate separately. Archive old material before reaching the limits. Screenshot sharing is controlled by your chosen MCP client. Do not include credentials or other people's private content in reference images.

[Procedural recipes](builder.md) · [Camera arguments](visuals.md) · [World and decoration tools](world.md) · [Gallery evidence](../VERIFICATION.md)
