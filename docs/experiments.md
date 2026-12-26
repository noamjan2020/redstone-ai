# Experiments and reusable designs

Codex defines the objective, designs candidate builds and decides which tests establish success. The bridge runs a bounded experiment on Minecraft's integrated server. It can search repeater timings independently, compare proposed repairs, retain every completed attempt and optionally apply the best passing candidate.

Use an empty part of the dedicated Creative lab. Include supports, inputs, outputs, any moving blocks, their destinations and a margin for updates in the test box. A regional checkpoint restores that box. Time, player actions, ordinary entities and effects beyond its edges persist.

## First experiment

Call `freeze {}` and inspect the box from `[-1,24,-1]` to `[3,27,1]`. Only proceed in a free area. If there is already a working machine, save it with a uniquely named `checkpoint` before building. Send this to `build`.

```json
{
  "blocks": [
    {"pos":[0,24,0],"state":"smooth_stone"},
    {"pos":[1,24,0],"state":"smooth_stone"},
    {"pos":[0,25,0],"state":"lever[face=floor,facing=north]"},
    {"pos":[1,25,0],"state":"redstone_lamp"}
  ]
}
```

Call `run_test` with this scenario. The lamp should light when the lever turns on at tick 1, stay lit through tick 5 and go dark at tick 6.

```json
{
  "objective": "Lamp pulse and vanilla release delay",
  "scenario": {
    "min": [-1,24,-1], "max": [3,27,1], "ticks": 7,
    "inputs": [
      {"tick":1,"pos":[0,25,0],"on":true},
      {"tick":2,"pos":[0,25,0],"on":false}
    ],
    "checks": [
      {"tick":0,"pos":[1,25,0],"properties":{"lit":"false"}},
      {"tick":1,"through":5,"pos":[1,25,0],"properties":{"lit":"true"}},
      {"tick":6,"through":7,"pos":[1,25,0],"properties":{"lit":"false"}}
    ],
    "integrity": [[1,25,0]], "repeats": 2, "reload": true
  }
}
```

Use the returned `id` to inspect the saved scenario and trace. A completed test leaves the box restored and simulation frozen. To test a repair, edit the design between runs and call `replay_test` with that ID.

## Rules for a scenario

All coordinates are absolute integer triples in the overworld. Both corners of the box are included. X and Z range from −48 to 47, Y from 16 to 79. Maximum volume is 32,768 blocks.

| Field | Meaning |
| --- | --- |
| `min`, `max`, `ticks`, `checks` | Required. The runner samples tick 0 and every game tick through `ticks`, from 0 to 1200. Set 0 for a static check. |
| `inputs` | Up to 512 actions with `tick`, `pos` and optional boolean `on`. Levers toggle by default. An explicit value sets the lever. Buttons accept a press only. Minecraft determines their release. |
| `checks` | 1–256 conditions with `tick`, `pos` and at least one expectation. Optional `through` requires the condition on **every** tick in the inclusive interval. All supplied fields must match. |
| `integrity` | Positions whose block IDs must stay equal to their initial IDs throughout each trial. Properties may change. Use an exact `state` check over an interval to pin settings too. |
| `repeats` | 1–20, default 1. Each trial starts from the same candidate checkpoint. A single mismatch fails that candidate. |
| `reload` | Default false. Save and reopen the lab before **each** trial, then compare block states, block entities and pending updates with the checkpoint. Divergence fails the trial. Reload clears transient game history and debugger recording. |
| `timeoutSeconds` | Default 240, range 1–300. Overall experiment deadline checked between operations. In-flight game calls and safe rollback can extend elapsed time. |

Valid check fields are `block` for an ID such as `redstone_lamp`, `state` for the exact serialized string from `inspect`, `properties` for selected string values such as `{"delay":"2","locked":"false"}`, and integer `power` or `bestNeighborSignal` from 0 through 15. Power is the block's own output. Best neighbor signal is incoming. A lit lamp can have zero output power.

At tick 0, scheduled external actions run first in array order and the game is sampled while frozen. Each later frame advances one vanilla tick, applies the actions scheduled there, then samples. For an exact rising edge, assert the previous low interval as well as the high interval. For rapid input tests, schedule a lever action on consecutive ticks. Same-tick actions complete before that tick's sample. Use the event debugger for transitions inside one tick.

The combined limit is 64 distinct input, output and integrity positions. Keep `(ticks + 1) × repeats × attempts` within 2400 frames. During a trial the server accepts only the owning session's stepping and declared button or lever positions for test actions. Other bridge writers are excluded across the experiment. Avoid manual edits while a test runs.

## Tool reference

| MCP tool | Arguments and effects |
| --- | --- |
| `run_test` | Required `objective` (1–200 characters) and `scenario`. Returns `id`, `passed`, `metrics`, trial counts, first mismatch and inferred hints when applicable. Checks the current machine and restores the box. |
| `replay_test` | Required integer `id` of a prior test. Runs the stored scenario against the **current** machine at its original coordinates. Saves a new result with a link in the response to the source ID. |
| `optimize` | Same required fields as `run_test`. Optional `variants`, `tune`, `attempts`, `metric` and `apply`. Returns ranked winner ID or null, individual attempts in execution order and whether a replacement was applied. |
| `memory_search` | Optional `query` substring in objective, name or failure reason, `verified` boolean, `kind` equal to `test` or `component`, exact `version`, `limit` from 1 to 50 (default 10) and `before` ID for older pages. Returns `items` newest first and `pending` recoveries. Works offline. |
| `memory_get` | Required `id`. Optional `section` of `summary` (default), `scenario`, `blueprint` or `trace`. For blueprint runs and trace rows use zero-based `offset` and `limit` from 1 to 512 (default 128). Works offline. |
| `remember_component` | Required `objective`, `min` and `max`. Stores a reusable state blueprint from the current lab with no verification claim. |
| `reuse_design` | Required `id`. Optional `dest` minimum corner (defaults to original) and `replace` boolean. Builds the saved states. Air is skipped by default. Setting `replace` true also clears saved air cells. Requires 1–8192 edits. Test again at the destination. |
| `recover_experiment` | Required `token` from `memory_search.pending`. Freezes and overwrites the original region with its recovery checkpoint. Verifies the restored state and clears that recovery on success. |

## Bounded repair and optimization

For an isolated line of lever, repeater and lamp along +X, start with the lever off, the repeater facing west at delay 1 and solid support under all three. The following `optimize` request asks for a four-game-tick delay between the input at tick 1 and a lamp transition at tick 5.

```json
{
  "objective":"Delay the lamp by four game ticks",
  "scenario":{
    "min":[-1,24,-1],"max":[3,27,1],"ticks":6,
    "inputs":[{"tick":1,"pos":[0,25,0],"on":true}],
    "checks":[
      {"tick":0,"through":4,"pos":[2,25,0],"properties":{"lit":"false"}},
      {"tick":5,"through":6,"pos":[2,25,0],"properties":{"lit":"true"}}
    ]
  },
  "tune":[[1,25,0]], "attempts":3, "metric":"latency", "apply":true
}
```

1. Test the existing machine first. This counts toward `attempts`, which defaults to 8 and can range from 1 to 16.
2. Supply up to 15 independent patches as `variants`. Each has a `name` and `blocks` in the same format as `build`. Each patch starts from the original design. Patches and probes must stay inside the box. Keep external controls and output identities fixed in a fair comparison.
3. The runner then explores changes to the initial delays of up to three repeaters in `tune`. It tries combinations nearest the original settings first. If neither patches nor positions are provided, it selects the first three repeaters in scan order. It stops at the attempt budget or when candidates run out.
4. Only candidates passing every trial are eligible. Lower scores win and ties keep the earlier result. With `apply:false` (default) the original stays in place. With `apply:true` a better passing candidate replaces it. Before trying the next patch, the runner retains the current best applicable design in a separate checkpoint.
5. Inspect failed observations, supply new candidate patches if needed and repeat. Save the working machine under a durable checkpoint name after verifying it. Codex chooses the objectives and architectural changes. The automatic parameter search covers repeater delays.

The default `blocks` score counts non-air cells, including supports in the selected region. `volume` measures the occupied bounding box. `latency` estimates the worst observed delay over passing checks and trials. For each check, it measures from the latest scheduled input at or before the check start to the beginning of the uninterrupted matching interval, floored at zero. The estimate assumes the latest input matters. Independent simultaneous controls can make it misleading. Use explicit timing windows for acceptance. `wallMs` includes communication and reload overhead.

## Reading evidence and recovering safely

A summary stores up to 12 direct mismatch examples and separate `inferred` timing or integrity hints. The trace contains the initial sample and each observed change as `[trial, tick, probeIndex, sample]`. Trials begin at 1, ticks and probe indices at 0. The `probes` array maps indices to coordinates. Storage keeps the first 4096 changed samples per attempt. `traceDropped` counts additional changes. Assertions still run on every frame. A missing transition in a truncated trace proves nothing about causation.

The private database at `data/experiments.sqlite3` stores objectives, test scenarios, compressed block blueprints, outcomes, failure details, benchmarks, timestamps and Minecraft versions. Blueprints use the scan palette and runs with X varying fastest, then Z, then Y. They contain block states only. Use named world checkpoints to retain container contents, scheduled ticks and queued block events. Replay and reuse require matching Minecraft versions. A verified record applies only to its recorded tests and environment. Database growth is capped at 32,768 SQLite pages, typically 128 MiB. Writes fail at capacity so older evidence stays intact. Stop the bridge and archive the database before starting a new one. Resolve pending recovery first.

If the game disconnects, restart the same lab and check `status`. After an emergency stop, inspect the lab and clear the latch with the local command `python configure.py reset-stop` when safe. Call `memory_search {}` and check `pending` before further edits. A pending record can also mean an experiment is still running in another window. On an interrupted run, use its token with `recover_experiment`. The restore overwrites that box, so preserve any later work separately first. Keep all corresponding `tmp_` checkpoints until recovery succeeds. The runner deletes its temporary checkpoints after verified restoration or successful application. A cleanup warning lists names to inspect.

Run `python -B -m unittest tests.test_engine -v` from the project folder for the isolated contract tests. They exercise scripted RPC transcripts and real SQLite persistence. The live game suite is separate.

