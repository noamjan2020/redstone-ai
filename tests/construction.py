"""Opt-in live construction checks. Requires an already running, empty Redstone AI lab bay."""
import json
import secrets
import time

from bridge.server import execute


BAY = {"min": [-40, 56, -40], "max": [-10, 79, -10]}
FLOOR = {"min": [-39, 57, -39], "max": [-11, 57, -11]}
ARCHES = {
    **BAY,
    "objective": "Arcade and garden construction test",
    "mode": "master",
    "seed": 45,
    "strict": True,
    "batchSize": 384,
    "components": {"beam": [{"pos": [0, 0, 0], "state": "oak_log[axis=x]"}]},
    "operations": [
        {"shape": "box", **FLOOR, "palette": ["stone_bricks", {"state": "andesite", "weight": 0.4}],
         "texture": "noise", "period": 5},
        {"shape": "arch", "min": [-38, 58, -38], "max": [-30, 64, -38],
         "state": "smooth_sandstone", "repeat": {"count": 3, "offset": [9, 0, 0]}},
        {"shape": "box", "min": [-38, 58, -35], "max": [-29, 61, -26], "state": "bricks"},
        {"shape": "hollow", "min": [-38, 58, -35], "max": [-29, 61, -26]},
        {"shape": "roof", "min": [-39, 62, -36], "max": [-28, 67, -25],
         "axis": "z", "profile": "gable", "state": "dark_oak_planks"},
        {"shape": "spiral", "min": [-36, 58, -33], "max": [-32, 63, -29],
         "state": "spruce_stairs", "core": "spruce_log"},
        {"shape": "cylinder", "min": [-24, 58, -35], "max": [-14, 63, -25], "hollow": True,
         "palette": ["stone", "calcite"], "texture": "gradient"},
        {"shape": "dome", "min": [-25, 64, -36], "max": [-13, 70, -24], "hollow": True,
         "state": "cyan_stained_glass"},
        {"shape": "sphere", "min": [-20, 71, -31], "max": [-18, 73, -29], "state": "gold_block"},
        {"shape": "bezier", "points": [[-38, 58, -20], [-30, 58, -12], [-20, 58, -23], [-12, 58, -17]],
         "state": "cut_sandstone"},
        {"shape": "tree", "min": [-37, 58, -18], "max": [-31, 67, -12]},
        {"shape": "component", "name": "beam", "pos": [-38, 58, -11], "rotation": 90, "symmetry": "x"},
        {"shape": "scale", "min": [-38, 58, -11], "max": [-38, 58, -11], "dest": [-26, 58, -13], "scale": 2},
    ],
}


def check(condition, message):
    if not condition:
        raise AssertionError(message)
    print("OK", message, flush=True)


def wait(key, predicate, seconds=35):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        row = execute("build_status", {"id": key})
        if predicate(row):
            return row
        if row["stage"] in {"failed", "cancelled", "needs_review", "recovery_required"}:
            raise AssertionError(row)
        time.sleep(.08)
    raise TimeoutError(f"Job {key} timed out at {row['stage']}")


def run():
    status = execute("status", {})
    check(status["world"] == "RedstoneAI-Lab" and status["active"]
          and not status["testing"] and not status["stopped"], "dedicated Creative lab available")
    execute("freeze", {})
    check(execute("materials", BAY)["count"] == 0, "reserved bay empty")
    key = "tmp_builder_test_" + secrets.token_hex(6)
    snapshot = {"name": key}
    execute("checkpoint", {**BAY, **snapshot})
    ids = []
    try:
        preview = execute("construct", {**ARCHES, "preview": True})
        check(preview["writable"] and preview["edits"] > 1000, "procedural preview fits the bay")
        check(execute("compare", snapshot)["changed"] == 0, "preview left blocks untouched")
        job = execute("construct", ARCHES)
        ids.append(job["id"])
        result = wait(job["id"], lambda r: r["stage"] == "complete")
        print(json.dumps({k: result[k] for k in ("id", "checked", "mismatchCount", "batches")}), flush=True)
        check(result["checked"] == preview["planned"] and result["mismatchCount"] == 0,
              "all requested geometry and explicit state properties matched")
        check(result["batches"] > 1, "bounded placement batches")
        probes = execute("sample", {"positions": [[-38, 58, -11], [-12, 58, -11],
                                                     [-25, 59, -12], [-19, 72, -30]]})["values"]
        check(all("axis=z" in probe["state"] for probe in probes[:3]), "component rotation, symmetry and scale")
        check(probes[3]["state"] == "minecraft:gold_block", "sphere center in game")
        for action in ("undo", "redo", "undo"):
            history = execute("build_history", {"id": job["id"], "action": action})
            count = execute("materials", BAY)["count"]
            check(count == (preview["edits"] if action == "redo" else 0), f"history {history['stage']}")

        live = execute("construct", {**BAY, "mode": "live", "speed": 24, "objective": "Live builder control test",
                                     "operations": [{"shape": "box", **FLOOR, "state": "polished_andesite"}]})
        key_id = live["id"]
        ids.append(key_id)
        wait(key_id, lambda r: r["stage"] == "building" and r["done"] > 0)
        execute("build_control", {"id": key_id, "action": "pause"})
        paused = wait(key_id, lambda r: r["stage"] == "paused")
        time.sleep(.5)
        check(execute("build_status", {"id": key_id})["done"] == paused["done"] > 0,
              "live pause stopped placement")
        execute("build_control", {"id": key_id, "action": "speed", "speed": 128})
        execute("build_control", {"id": key_id, "action": "resume"})
        resumed = wait(key_id, lambda r: r["stage"] == "building" and r["done"] > paused["done"])
        check(resumed["speed"] == 128, "resumed with updated rate")
        execute("build_control", {"id": key_id, "action": "cancel"})
        wait(key_id, lambda r: r["stage"] == "cancelled")
        diff = execute("compare", snapshot)
        check(diff["changed"] == 0 and not diff["pendingChanged"], "cancel restored bay and pending updates")
    finally:
        # Never release a recovery point until the bay compares clean.
        for job_id in reversed(ids):
            row = execute("build_status", {"id": job_id})
            if row["stage"] in {"planning", "saving", "building", "paused", "checking", "archiving"}:
                if row["command"] != "cancel":
                    execute("build_control", {"id": job_id, "action": "cancel"})
                wait(job_id, lambda r: r["stage"] in {"cancelled", "complete", "failed"})
            if execute("build_status", {"id": job_id})["stage"] == "recovery_required":
                raise RuntimeError(f"Resolve interrupted test {job_id} first. Backup preserved as {key}")
        diff = execute("compare", snapshot)
        if diff["changed"] or diff["pendingChanged"]:
            execute("restore", snapshot)
        diff = execute("compare", snapshot)
        check(diff["changed"] == 0 and not diff["pendingChanged"], "original test area restored")
        for job_id in ids:
            execute("build_history", {"id": job_id, "action": "forget", "confirm": True})
        execute("drop_checkpoint", snapshot)
        check(key not in execute("checkpoints", {})["names"], "temporary test checkpoint removed")


if __name__ == "__main__":
    run()
