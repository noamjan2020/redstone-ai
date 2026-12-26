# Simulation and event debugger

## Connecting

Launch the dedicated Fabric profile yourself, then call `lab_open {}` to attach. For visual inspection, choose the visual profile and confirm with `lab_open {"mode":"visual"}`. Save and relaunch to change mode. With your approval, `lab_close {}` saves and exits. Restarting clears in-memory undo and traces. Preserve work in a named checkpoint.

`status {}` reports the release, mode, simulation tick, stop latch, tracing, experiment state, current objective and most recent operation. `progress` takes an objective plus optional operation, progress from 0 to 1, attempt, passed and failed values. Those are dashboard messages. Use the measured experiment results for verification.

| Control | Use |
| --- | --- |
| `freeze {}` | Freeze simulation. The client can move. |
| `step {"ticks":1}` | Advance a frozen world. A request can cover 1–200 game ticks. Longer runs temporarily target 100 TPS. Check the returned tick and any hit. |
| `resume {}` | Return to normal world time. |
| `reload {}` | Save and load a new server generation. Checkpoint before reloading. |
| `stop {}` | Interrupt stepping, freeze, clear the active input session and latch across restarts. K opens the dashboard's equivalent stop button in visual mode. |
| `python configure.py reset-stop` | Run locally after checking for interrupted work. Inspect `memory_search` and `build_status` before new edits. |
| `trace_start` | Supply inclusive min/max, optional positions for 1–64 probes, minPulse in game ticks and maxTicks up to 12,000. Starts a new trace and samples the current state. |
| `breakpoint` | Give pos and kind of state or power. Power requires a sampled probe and can match equals from 0 through 15. Send an empty object to clear. |
| `trace_read` | Fetch events, latest sequence, discarded count, status and possible hit. Use after for paging and limit from 1 to 1,000. |
| `trace_stop {}` | End recording. The last in-memory trace stays readable until another trace or restart. |

## Reproduce the timing measurement

In the supplied local world the circuit at the origin uses a west-facing repeater with delay 2. Inspect it first. In a fresh lab use the [engineering suite](../tests/lab_smoke.py) to create a self-cleaning version above the gallery.

1. Freeze and save a unique checkpoint over `[-1,24,-1]` through `[3,27,1]`. Make sure the lever is off.
2. Call `trace_start` with `{"min":[-1,24,-1],"max":[3,27,1],"positions":[[0,25,0],[1,25,0],[2,25,0]],"minPulse":2}`.
3. Set `breakpoint {"pos":[1,25,0],"kind":"power","equals":15}`. Call `input {"pos":[0,25,0],"on":true}`, then `step {"ticks":20}`.
4. Inspect the reported hit and call `trace_read {"after":0,"limit":300}`. In the tested circuit the repeater powered after four game ticks. After recording, stop the trace and restore the checkpoint you just made.

## What the events establish

Each event has an increasing sequence number and Minecraft game tick. State changes, selected neighbor callbacks, scheduled ticks, piston requests and their acceptance, and sampled outgoing power are direct observations. The order is the order observed by the installed hooks. A scheduled request need not execute, and outgoing power can be zero on a lit lamp. A breakpoint takes effect at a safe boundary, so other updates in that tick can finish.

A shortPulse, multipleWrites, obstruction candidate or path is a diagnostic hypothesis. Confirm it with the adjacent state, queue, moving piston data and a replay. Multiple writes in one tick may be intentional. Sampled power can miss a pulse completely contained within one tick. The recorder keeps 16,384 rows, with a budget of 4,096 per game tick. Check discarded before interpreting an incomplete trace. Narrow the region or probe list and repeat if needed.

The trace hooks read the engine's behavior. They do not reschedule ticks or implement their own propagation rules. Capturing a busy area can cost CPU time. The on/off equivalence check in tests/lab_smoke.py covers a specific five-tick fixture.

See [test scenarios and optimization](experiments.md), [world data](world.md) and [diagrams](visuals.md).
