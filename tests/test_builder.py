"""Offline geometry and control-plane tests. No Minecraft launcher or lab credentials."""
from __future__ import annotations

import contextlib
import itertools
import math
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from bridge import builder, geometry as geo

AREA = {"min": [-7, 20, -7], "max": [7, 36, 7]}
BOX = {"min": [-3, 22, -3], "max": [3, 28, 3]}
BRICK = {"shape": "box", **BOX, "state": "bricks"}
LOG = "minecraft:oak_log[axis=x]"


def recipe(*ops, **kwargs):
    return {**AREA, "operations": list(ops), **kwargs}


class ProtocolFixture:
    """Sparse cells and logged RPCs for exercising the Python client in isolation."""
    def __init__(self):
        self.values = {}
        self.calls = []
        self.checkpoints = {}
        self.reject_batch = self.interrupt_batch = -1
        self.batches = 0
        self.offline = self.mismatch = False

    def contents(self, area):
        return {p: s for p, s in self.values.items() if geo.inside(area, p)}

    def __call__(self, name, args):
        if self.offline:
            raise RuntimeError("Disconnected")
        self.calls.append((name, args))
        if name == "transform_states":
            # Explicit oracle for a 90-degree log transform only.
            rotated = [s.replace("axis=x", "axis=z") if args["rotation"] == 90 else s for s in args["states"]]
            return {"states": rotated}
        if name == "scan":
            dims = geo.extent(args)
            assert math.prod(dims) <= 32768
            region = self.contents(args)
            if not region:
                return {**args, "palette": [geo.AIR], "runs": [[math.prod(dims), 0]]}
            xs, ys, zs = [range(a, b+1) for a, b in zip(args["min"], args["max"])]
            cells = (region.get((x, y, z), geo.AIR) for y, z, x in itertools.product(ys, zs, xs))
            palette, runs = {}, []
            for s, group in itertools.groupby(cells):
                runs.append([len(list(group)), palette.setdefault(s, len(palette))])
            return {**args, "palette": list(palette), "runs": runs}
        if name == "checkpoints":
            return {"names": list(self.checkpoints)}
        if name == "checkpoint":
            assert math.prod(geo.extent(args)) <= 32768 and args["name"] not in self.checkpoints
            self.checkpoints[args["name"]] = (args, self.contents(args))
        elif name == "drop_checkpoint":
            self.checkpoints.pop(args["name"])
        elif name == "compare":
            area, data = self.checkpoints[args["name"]]
            return {"changed": int(self.contents(area) != data), "pendingChanged": False}
        elif name == "restore":
            area, data = self.checkpoints[args["name"]]
            for p in self.contents(area):
                del self.values[p]
            self.values.update(data)
        elif name == "build":
            assert args["mode"] == "architecture" and len(args["blocks"]) <= 2048
            assert math.prod(geo.extent(args["bounds"])) <= 32768
            self.batches += 1
            if self.batches == self.reject_batch:
                raise RuntimeError("Placement failed")
            for b in args["blocks"]:
                p = tuple(b["pos"])
                assert geo.inside(args["bounds"], p)
                if geo._air(b["state"]):
                    self.values.pop(p, None)
                else:
                    self.values[p] = b["state"]
            if self.batches == self.interrupt_batch:
                self.offline = True
                raise RuntimeError("Server stopped during edit")
            return {"changed": len(args["blocks"])}
        elif name == "verify_blocks":
            rows = [{"pos": b["pos"], "expected": b["state"]} for b in args["blocks"]
                    if self.mismatch or self.values.get(tuple(b["pos"]), geo.AIR) != b["state"]]
            return {"requested": len(args["blocks"]), "mismatches": rows[:128], "mismatchCount": len(rows)}
        elif name == "status":
            return {"stopped": False, "frozen": True}
        elif name not in {"freeze", "progress", "step"}:
            raise AssertionError(f"Unknown RPC {name}")
        return {}


class Geometry(unittest.TestCase):
    def setUp(self):
        self.rpc = ProtocolFixture()

    def compile(self, *ops, **kwargs):
        args = recipe(*ops, **kwargs)
        builder._VALIDATORS["construct"](args)
        return geo.Compiler(self.rpc, args).compile()[0]

    def test_guide_and_shapes(self):
        example = builder._GUIDE["example"]
        builder._VALIDATORS["construct"](example)
        self.assertGreater(len(geo.Compiler(self.rpc, example).compile()[0]), 100)
        shapes = {"box", "fill", "sphere", "dome", "cylinder", "cone", "organic", "ellipse", "circle",
                  "arch", "vault", "roof", "spiral", "terrain", "tree", "cliff"}
        for shape in shapes:
            with self.subTest(shape=shape):
                edits = self.compile({**BRICK, "shape": shape})
                self.assertGreater(len(edits), 1)
                self.assertTrue(all(geo.inside(BOX, p) for p in edits))

    def test_curve_line_polygon_tubes(self):
        points = [[-4, 23, -4], [-4, 23, 4], [4, 23, 4], [4, 23, -4]]
        for shape in ("bezier", "line", "path", "river", "waterfall", "polygon"):
            with self.subTest(shape=shape):
                edits = self.compile({"shape": shape, "points": points, "state": "stone"})
                self.assertTrue(all(tuple(p) in edits for p in (points[0], points[-1])))
                if shape == "polygon":
                    self.assertIn((0, 23, 0), edits)
        edits = self.compile({"shape": "line", "points": [[-3, 23, -3], [3, 29, 3]], "state": "stone"})
        self.assertEqual(len(edits), 7)
        self.assertIn((0, 26, 0), edits)
        channel = self.compile({"shape": "river", "points": points[:2], "width": 2, "under": "clay"})
        self.assertEqual(channel[-3, 22, -3], "clay")
        self.assertEqual(channel[-4, 23, -3], "water")

    def test_hollow_replace_and_caching(self):
        edits = self.compile(BRICK, {"shape": "hollow", **BOX},
                             {"shape": "replace", **BOX, "match": "bricks", "state": "dirt"})
        self.assertEqual(len(edits), 343 - 125)
        self.assertIn("dirt", edits.values())
        self.assertNotIn((0, 24, 0), edits)
        self.assertEqual(sum(n == "scan" for n, _ in self.rpc.calls), 1)
        self.assertNotIn((0, 25, 0), self.compile({**BRICK, "shape": "sphere", "hollow": True}))

    def test_palette_seed_and_gradient(self):
        op = {**BRICK, "palette": ["stone", {"state": "dirt", "weight": 2}]}
        for texture in ("weighted", "noise"):
            a = self.compile({**op, "texture": texture}, seed=23)
            self.assertEqual(a, self.compile({**op, "texture": texture}, seed=23))
            self.assertNotEqual(a, self.compile({**op, "texture": texture}, seed=12))
        gradient = self.compile({**op, "texture": "gradient"})
        self.assertEqual(gradient[0, 22, 0], "stone")
        self.assertEqual(gradient[0, 28, 0], "dirt")
        pattern = self.compile({**op, "texture": "pattern", "period": 2})
        self.assertEqual(pattern[0, 24, 0], "dirt")

    def test_copy_component_symmetry_repeat_transform_states(self):
        edits = self.compile({"shape": "blocks", "blocks": [{"pos": [-3, 22, -3], "state": LOG}]},
                             {"shape": "copy", "min": [-3, 22, -3], "max": [-3, 22, -3],
                              "dest": [3, 22, 3], "rotation": 90})
        self.assertEqual(edits[3, 22, 3], "minecraft:oak_log[axis=z]")
        part = {"shape": "component", "name": "post", "pos": [-2, 22, -2], "symmetry": "both",
                "repeat": {"count": 3, "offset": [0, 2, 0]}}
        edits = self.compile(part, components={"post": [{"pos": [0, 0, 0], "state": LOG}]})
        self.assertEqual(len(edits), 12)
        self.assertIn((2, 26, 2), edits)
        mirrors = [a["mirror"] for n, a in self.rpc.calls if n == "transform_states"]
        self.assertIn("x", mirrors)
        self.assertIn("z", mirrors)

    def test_scaled_solids_and_fine_details(self):
        self.rpc.values[-2, 22, -2] = "stone"
        self.rpc.values[-1, 22, -2] = "lantern"
        op = {"shape": "scale", "min": [-2, 22, -2], "max": [-1, 22, -2], "dest": [0, 22, 0], "scale": 2}
        self.assertEqual(len(self.compile(op)), 9)
        self.assertEqual(len(self.compile({**op, "detail": False})), 16)

    def test_spiral_turns_and_tree(self):
        spiral = self.compile({**BRICK, "shape": "spiral", "state": "oak_stairs", "core": "stone"})
        self.assertEqual(spiral[0, 25, 0], "stone")
        self.assertIn("facing=east", spiral[-3, 22, -3])
        self.assertIn("facing=south", spiral[3, 28, -3])
        tree = self.compile({"shape": "tree", **BOX})
        self.assertEqual(tree[0, 22, 0], "oak_log")
        self.assertIn("oak_leaves[persistent=true]", tree.values())

    def test_smoothing_and_vegetation(self):
        ground = {"shape": "box", "min": [-3, 22, -3], "max": [3, 22, 3], "state": "dirt"}
        edits = self.compile(ground, {"shape": "vegetation", **BOX, "density": 1})
        self.assertEqual(edits[0, 23, 0], "short_grass")
        edits = self.compile(ground, {"shape": "block", "pos": [0, 24, 0], "state": "dirt"},
                             {"shape": "smooth", **BOX})
        self.assertNotIn((0, 24, 0), edits)

    def test_reject_limits_outside_repeat_and_invalid_shape(self):
        for op, kwargs in [
            (BRICK, {"limit": 10}), ({**BRICK, "repeat": {"count": 3, "offset": [6, 0, 0]}}, {}),
            ({"shape": "circle", "min": [-3, 24, -1], "max": [3, 24, 1], "state": "dirt"}, {}),
            ({"shape": "line", "points": [[0, 0, 0], [2, 0, 2]], "state": "dirt"}, {}),
            ({"shape": "box", **BOX}, {}),
        ]:
            with self.subTest(op=op), self.assertRaises(ValueError):
                self.compile(op, **kwargs)
        self.assertFalse(any(op == "build" for op, _ in self.rpc.calls))



class Builder(unittest.TestCase):
    def setUp(self):
        self.rpc = ProtocolFixture()
        work = Path(__file__).resolve().parents[1] / "work"
        directory = tempfile.TemporaryDirectory(dir=work if work.is_dir() else None)
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        # Redirect even the cross-process lock to temporary storage.
        lock = patch("bridge.link.DATA", self.root)
        lock.start()
        self.addCleanup(lock.stop)

    def invoke(self, name, **args):
        return builder.execute(name, args, self.rpc, self.root)

    def build(self, *ops, **kwargs):
        return self.invoke("construct", **recipe(*ops, **kwargs))

    def wait(self, key, stages):
        until = time.monotonic() + 8
        while time.monotonic() < until:
            row = self.invoke("build_status", id=key)
            if row["stage"] in stages:
                return row
            time.sleep(.03)
        self.fail(f"Job stage {row['stage']}, expected {stages}")

    def history(self, key, action, **kwargs):
        with builder.exclusive():
            return self.invoke("build_history", id=key, action=action, **kwargs)

    def test_preview_and_occupied_cell_safety(self):
        self.rpc.values[0, 23, 0] = "dirt"
        report = self.build(BRICK, preview=True)
        self.assertFalse(report["writable"])
        self.assertFalse(any(op in ("freeze", "build", "checkpoint") for op, _ in self.rpc.calls))
        self.assertEqual(self.build(BRICK)["stage"], "failed")
        self.assertEqual(self.rpc.batches, 0)
        self.assertEqual(self.build(BRICK, overwrite=True)["stage"], "complete")
        self.assertEqual(self.build(BRICK)["stage"], "unchanged")

    def test_tiling_archive_and_cross_session_undo_redo(self):
        box = {"min": [-39, 24, -16], "max": [39, 37, 16]}
        op = {"shape": "box", **box, "state": "stone"}
        result = self.invoke("construct", operations=[op], **box, plan_id=13, mode="master")
        key = result["id"]
        self.assertEqual(result["stage"], "complete", result.get("error"))
        self.assertEqual(result["plan_id"], 13)
        self.assertEqual(result["checked"], 79*14*33)
        self.assertGreater(len(result["snapshots"]), 1)
        self.assertEqual(self.history(key, "recipe")["recipe"]["operations"], [op])
        self.assertEqual(self.history(key, "undo")["stage"], "undone")
        self.assertFalse(self.rpc.values)
        self.assertEqual(self.history(key, "redo")["stage"], "redone")
        self.assertEqual(len(self.rpc.values), 79*14*33)
        with self.assertRaises(ValueError):
            self.history(key, "forget")
        self.history(key, "forget", confirm=True)
        self.assertFalse(self.rpc.checkpoints)
        self.assertFalse(self.invoke("build_status")["jobs"])

    def test_history_conflict_does_not_silently_overwrite(self):
        key = self.build(BRICK)["id"]
        self.rpc.values[0, 24, 0] = "diamond_block"
        with self.assertRaisesRegex(RuntimeError, "World differs"):
            self.history(key, "undo")
        self.assertEqual(self.rpc.values[0, 24, 0], "diamond_block")
        self.assertFalse(any(op == "restore" for op, _ in self.rpc.calls))

    def test_batch_failure_rolls_back(self):
        self.rpc.reject_batch = 2
        result = self.build(BRICK, batchSize=40)
        self.assertEqual(result["stage"], "failed")
        self.assertFalse(self.rpc.values)
        self.assertFalse(self.rpc.checkpoints)

    def test_disconnected_partial_batch_preserves_checkpoints(self):
        self.rpc.interrupt_batch = 1
        result = self.build(BRICK, batchSize=40)
        self.assertEqual(result["stage"], "recovery_required")
        self.assertTrue(self.rpc.values)
        self.rpc.offline = False
        with self.assertRaisesRegex(ValueError, "interrupted"):
            self.build(BRICK)
        with self.assertRaisesRegex(ValueError, "confirm"):
            self.history(result["id"], "recover")
        recovered = self.history(result["id"], "recover", confirm=True)
        self.assertEqual(recovered["stage"], "recovered")
        self.assertFalse(self.rpc.values)

    def test_permissive_and_strict_validation(self):
        self.rpc.mismatch = True
        result = self.build(BRICK, strict=True)
        self.assertEqual(result["stage"], "failed")
        self.assertFalse(self.rpc.values)
        result = self.build(BRICK)
        self.assertEqual(result["stage"], "needs_review")
        self.assertEqual(len(result["mismatches"]), 16)
        self.assertEqual(result["mismatchCount"], 343)

    def test_live_pause_rate_resume_exclusive_and_cancel(self):
        key = self.build(BRICK, mode="live", speed=10)["id"]
        self.wait(key, {"building"})
        self.invoke("build_control", id=key, action="pause")
        paused = self.wait(key, {"paused"})
        time.sleep(.18)
        self.assertEqual(self.invoke("build_status", id=key)["done"], paused["done"])
        with self.assertRaisesRegex(RuntimeError, "active"):
            self.build(BRICK)
        self.invoke("build_control", id=key, action="speed", speed=128)
        self.invoke("build_control", id=key, action="resume")
        self.assertEqual(self.wait(key, {"building"})["speed"], 128)
        self.invoke("build_control", id=key, action="cancel")
        self.wait(key, {"cancelled"})
        self.assertFalse(self.rpc.values)
        self.assertFalse(self.rpc.checkpoints)

    def test_quota_fails_before_first_write(self):
        self.rpc.checkpoints.update((f"manual_{i}", None) for i in range(120))
        result = self.build(BRICK)
        self.assertEqual(result["stage"], "failed")
        self.assertFalse(self.rpc.batches)
        self.assertEqual(len(self.rpc.checkpoints), 120)

    def test_mode_budget_and_explicit_step(self):
        result = self.build(BRICK, mode="fast", settleTicks=2, batchSize=80)
        self.assertEqual(result["stage"], "complete", result.get("error"))
        self.assertGreaterEqual(result["batches"], 5)
        self.assertIn(("step", {"ticks": 2}), self.rpc.calls)


if __name__ == "__main__":
    unittest.main()
