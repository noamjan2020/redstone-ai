"""Contract tests for the Python runner. No Minecraft simulation or game launch.

The RPC fixture supplies explicit observation transcripts. Actual integrated-server
acceptance is reported separately by the live test suite.
"""
import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from bridge.engine import Engine, TOOLS, _cells, _matches

LEVER = "minecraft:lever[face=floor,facing=east,powered=false]"
REPEATER = "minecraft:repeater[delay=1,facing=west,locked=false,powered=false]"
LAMP = "minecraft:redstone_lamp[lit=false]"
A, B, C = [0, 24, 0], [1, 24, 0], [2, 24, 0]
BOX = {"min": A, "max": C}


def value(state, power=0, best=0):
    return {"state": state, "power": power, "bestNeighborSignal": best}


# The literal frames below exercise the runner independently of Minecraft.
LOW = [value(LEVER), value(LAMP)]
HIGH = [value(LEVER.replace("false", "true"), 15), value(LAMP.replace("false", "true"), best=15)]
CASE = {"objective": "lamp probe", "scenario": {
    **BOX, "ticks": 3, "inputs": [{"tick": 1, "pos": A, "on": True}],
    "checks": [{"tick": 0, "pos": C, "state": LAMP}, {"tick": 2, "through": 3, "pos": C,
                "block": "redstone_lamp", "properties": {"lit": "true"}, "bestNeighborSignal": 15}],
    "integrity": [C],
}}


class Transcript:
    """Bounded RPC contract fixture. Frames are read in order, never inferred from a circuit."""
    def __init__(self):
        self.frames = [[LOW, LOW, HIGH, HIGH]]
        self.layout = [LEVER, REPEATER, LAMP]
        self.calls = []
        self.lock = None
        self.clock = 121
        self.snapshots = {}
        self.trial = -1
        self.offset = 0
        self.version = "26.4.1"
        self.abort = self.reload_change = self.offline = self.drift = False
        self.pending_change = self.broken_restore = False

    def __call__(self, op, a):
        self.calls.append((op, a))
        if self.offline:
            raise RuntimeError("offline")
        if self.lock is not None and op not in {"status", "step", "input", "sample", "test_end"}:
            raise AssertionError(f"Illegal {op} inside test")
        if op == "status":
            return {"version": self.version, "frozen": True, "tick": self.clock}
        if op == "scan":
            return {**BOX, "palette": self.layout[:], "runs": [[1, 0], [1, 1], [1, 2]]}
        if op == "test_begin":
            self.lock = a["inputs"]
            self.trial += 1
            self.offset = 0
        elif op == "test_end":
            self.lock = None
        elif op == "input":
            assert a["pos"] in self.lock
        elif op == "step":
            self.clock += a["ticks"]
            self.offset += a["ticks"]
            return {"tick": self.clock}
        elif op == "sample":
            assert self.lock is not None and a["positions"] == [A, C]
            if self.abort:
                self.offline = True
                raise RuntimeError("offline")
            return {"tick": self.clock + int(self.drift), "values": self.frames[self.trial][self.offset]}
        elif op == "checkpoint":
            assert a["name"] not in self.snapshots or a["overwrite"]
            self.snapshots[a["name"]] = self.layout[:]
        elif op == "checkpoints":
            return {"names": list(self.snapshots)}
        elif op == "restore":
            self.layout = self.snapshots[a["name"]][:]
            self.pending_change = False
            if self.broken_restore:
                self.layout[0] = "minecraft:stone"
        elif op == "compare":
            original = self.snapshots[a["name"]]
            changes = [{"pos": [i, 24, 0], "before": old, "after": new, "entityChanged": False}
                       for i, (old, new) in enumerate(zip(original, self.layout)) if old != new]
            return {"changed": len(changes), "changes": changes, "pendingChanged": self.pending_change}
        elif op == "drop_checkpoint":
            assert a["name"].startswith("tmp_")
            del self.snapshots[a["name"]]
        elif op == "build":
            for block in a["blocks"]:
                if block["pos"] in (A, B, C):
                    self.layout[block["pos"][0]] = block["state"]
        elif op == "reload":
            if self.reload_change:
                self.layout[1] = "minecraft:stone"
        elif op not in {"progress", "freeze"}:
            raise AssertionError(f"Unexpected RPC {op}")
        return {}


class EngineContract(unittest.TestCase):
    def setUp(self):
        work = Path(__file__).resolve().parents[1] / "work"
        self.data = tempfile.TemporaryDirectory(dir=work if work.is_dir() else None)
        self.addCleanup(self.data.cleanup)
        self.rpc = Transcript()
        self.engine = Engine(Path(self.data.name), self.rpc)
        self.case = copy.deepcopy(CASE)

    def run_tool(self, name="run_test", args=None):
        return self.engine.execute(name, self.case if args is None else args)

    def test_tools_json_and_names(self):
        self.assertEqual(len(TOOLS), len({t["name"] for t in TOOLS}))
        self.assertEqual(TOOLS, json.loads(json.dumps(TOOLS, allow_nan=False)))

    def test_repeats_reload_and_trace(self):
        self.rpc.frames *= 2
        self.case["scenario"].update(repeats=2, reload=True)
        result = self.run_tool()
        self.assertTrue(result["passed"])
        self.assertEqual(result["metrics"]["latency"], 1)
        self.assertEqual(len(result["trials"]), 2)
        self.assertFalse(self.rpc.snapshots)
        self.assertEqual(sum(n == "reload" for n, _ in self.rpc.calls), 2)
        self.assertEqual([a for n, a in self.rpc.calls if n == "input"], [{"pos": A, "on": True}] * 2)
        trace = self.run_tool("memory_get", {"id": result["id"], "section": "trace", "offset": 2, "limit": 1})
        self.assertEqual(trace["total"], 8)
        self.assertEqual(trace["trace"], [[1, 2, 0, HIGH[0]]])

    def test_single_failure_invalidates_all_repeats(self):
        self.case["scenario"]["repeats"] = 2
        self.rpc.frames.append([LOW, LOW, HIGH, LOW])
        result = self.run_tool()
        self.assertFalse(result["passed"])
        self.assertEqual(result["firstFailure"]["trial"], 2)
        self.assertEqual(result["firstFailure"]["tick"], 3)
        self.assertEqual(self.run_tool("memory_search", {"verified": True})["items"], [])

    def test_inferred_pulse_never_claims_observed_cause(self):
        self.rpc.frames = [[LOW, HIGH, LOW, HIGH]]
        self.case["scenario"]["checks"][1]["tick"] = 1
        result = self.run_tool()
        self.assertIn("pulse", result["inferred"][0]["inference"])
        self.assertEqual(result["firstFailure"]["observed"], LOW[1])
        self.assertEqual(result["mismatches"], 1)

    def test_integrity_checked_even_outside_timing_window(self):
        self.rpc.frames[0][1] = [LOW[0], value("minecraft:air")]
        result = self.run_tool()
        self.assertEqual(result["firstFailure"]["expected"], {"integrity": "minecraft:redstone_lamp"})
        self.assertEqual(result["firstFailure"]["tick"], 1)

    def test_reload_divergence_fails_even_when_probes_pass(self):
        self.rpc.reload_change = True
        self.case["scenario"]["reload"] = True
        result = self.run_tool()
        self.assertEqual(result["trials"][0]["reloadChanges"], 1)
        self.assertFalse(result["passed"])
        self.assertEqual(self.rpc.layout[1], REPEATER)

    def test_changed_pending_queue_fails_reload(self):
        self.rpc.pending_change = True
        self.case["scenario"]["reload"] = True
        result = self.run_tool()
        self.assertFalse(result["passed"])
        self.assertEqual(result["firstFailure"]["observed"], {"pendingChanged": True})
        self.assertIsNone(result["firstFailure"]["pos"])

    def test_unverified_rollback_keeps_original_checkpoint(self):
        self.rpc.broken_restore = True
        with self.assertRaisesRegex(RuntimeError, "Recovery pending"):
            self.run_tool()
        pending = self.run_tool("memory_search", {})["pending"][0]
        self.assertIn(pending["original"], self.rpc.snapshots)
        self.rpc.broken_restore = False
        self.run_tool("recover_experiment", {"token": pending["token"]})
        self.assertEqual(self.rpc.layout[0], LEVER)

    def test_replay_on_current_machine(self):
        self.rpc.frames.append([LOW] * 4)
        key = self.run_tool()["id"]
        self.engine = Engine(Path(self.data.name), self.rpc)
        replay = self.run_tool("replay_test", {"id": key})
        self.assertFalse(replay["passed"])
        self.assertEqual(replay["replayed"], key)
        self.assertNotEqual(replay["id"], key)
        self.assertFalse(any(n == "build" for n, _ in self.rpc.calls))
        self.assertEqual(len(self.run_tool("memory_search", {"query": "LAMP", "kind": "test"})["items"]), 2)
        self.assertEqual(self.run_tool("memory_search", {"query": "' OR 1=1 --"})["items"], [])

    def test_component_recall_and_version_gate(self):
        key = self.run_tool("remember_component", {**BOX, "objective": "Probe"})["id"]
        self.assertFalse(self.run_tool("memory_get", {"id": key})["verified"])
        with self.assertRaisesRegex(ValueError, "no recorded test"):
            self.run_tool("replay_test", {"id": key})
        self.run_tool("reuse_design", {"id": key, "dest": [4, 25, -1]})
        self.assertEqual(self.rpc.calls[-1][1]["blocks"][2], {"pos": [6, 25, -1], "state": LAMP})
        self.rpc.version = "different"
        with self.assertRaisesRegex(ValueError, "requires Minecraft"):
            self.run_tool("reuse_design", {"id": key})

    def test_tuning_bound_and_keeps_winner_before_later_failure(self):
        self.rpc.frames = [[LOW] * 4, [LOW, LOW, HIGH, HIGH], [LOW] * 4]
        self.case.update(tune=[B], attempts=3, apply=True)
        result = self.run_tool("optimize")
        self.assertTrue(result["applied"])
        self.assertEqual(len(result["attempts"]), 3)
        self.assertEqual(result["id"], result["attempts"][1]["id"])
        self.assertEqual(self.rpc.layout[1], REPEATER.replace("delay=1", "delay=2"))
        self.assertFalse(self.rpc.snapshots)

    def test_experiment_never_applies_failures(self):
        self.rpc.frames = [[LOW] * 4, [LOW] * 4]
        self.case.update(attempts=2, apply=True)
        result = self.run_tool("optimize")
        self.assertIsNone(result["id"])
        self.assertTrue(result["restored"])
        self.assertEqual(self.rpc.layout[1], REPEATER)

    def test_candidate_benchmark_defaults_to_restore(self):
        self.rpc.frames *= 2
        self.case.update(variants=[{"name": "smaller", "blocks": [{"pos": B, "state": "minecraft:air"}]}])
        result = self.run_tool("optimize")
        self.assertEqual(result["id"], result["attempts"][1]["id"])
        self.assertTrue(result["restored"])
        self.assertEqual(self.rpc.layout[1], REPEATER)

    def test_corrupt_scan_and_state_helpers(self):
        scan = {"min": [0, 16, 0], "max": [1, 17, 1], "runs": [[8, 0]], "palette": [LAMP]}
        self.assertEqual([p for p, _ in _cells(scan)][3:5], [(1, 16, 1), (0, 17, 0)])
        for runs in ([[9, 0]], [[-1, 0]], [[1, 2]], [[7, 0]]):
            with self.assertRaises(RuntimeError):
                list(_cells({**scan, "runs": runs}))
        self.assertTrue(_matches({"properties": {"powered": "true"}, "power": 15}, HIGH[0]))
        self.assertFalse(_matches({"block": "stone"}, HIGH[0]))

    def test_validation_precedes_all_rpc(self):
        for delta in [
            {"inputs": [{"tick": 0, "pos": B, "state": "minecraft:stone"}]},
            {"inputs": [{"tick": 0, "pos": [4, 24, 0]}]}, {"ticks": False}, {"ticks": 1},
            {"max": [1, 24, 0]}, {"min": [0, 0, 0]}, {"checks": [{"tick": 1, "pos": C}]},
            {"ticks": 1200, "repeats": 2}, {"checks": []},
            {"checks": [{"tick": 1, "through": 0, "pos": C, "power": 1}]},
        ]:
            with self.subTest(delta=delta), self.assertRaises(ValueError):
                self.run_tool("run_test", {**CASE, "scenario": {**CASE["scenario"], **delta}})
        self.case.update(variants=[{"name": "unsafe", "blocks": [{"pos": [3, 24, 0], "state": "stone"}]}])
        with self.assertRaises(ValueError):
            self.run_tool("optimize")
        self.assertEqual(self.rpc.calls, [])

    def test_tick_drift_aborts_without_verified_record(self):
        self.rpc.drift = True
        with self.assertRaisesRegex(RuntimeError, "out-of-order"):
            self.run_tool()
        self.assertFalse(self.rpc.snapshots)
        self.assertIsNone(self.rpc.lock)
        self.assertFalse(self.run_tool("memory_search", {})["items"][0]["verified"])

    def test_deadline_restores_original(self):
        self.case["scenario"]["timeoutSeconds"] = 1
        with patch("bridge.engine.time.monotonic", side_effect=[0, 0, 0, 0, 0, 2]):
            with self.assertRaisesRegex(TimeoutError, "timeout"):
                self.run_tool()
        self.assertFalse(self.rpc.snapshots)
        self.assertIsNone(self.rpc.lock)

    def test_restart_after_disconnect_preserves_recovery(self):
        self.rpc.abort = True
        with self.assertRaisesRegex(RuntimeError, "Recovery pending"):
            self.run_tool()
        self.engine = Engine(Path(self.data.name), self.rpc)
        pending = self.run_tool("memory_search", {})["pending"]
        self.assertEqual(len(pending), 1)
        with self.assertRaisesRegex(RuntimeError, "Interrupted"):
            self.run_tool()
        with self.assertRaisesRegex(ValueError, "Unknown recovery"):
            self.run_tool("recover_experiment", {"token": "invalid"})
        self.rpc.lock = None
        self.rpc.offline = False
        self.run_tool("recover_experiment", {"token": pending[0]["token"]})
        self.assertFalse(self.rpc.snapshots)
        self.assertFalse(self.run_tool("memory_search", {})["pending"])


if __name__ == "__main__":
    unittest.main()

