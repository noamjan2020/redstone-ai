"""Bounded experiments against an authenticated Redstone AI game session.

Only the server simulates a circuit. The runner sequences external inputs, evaluates
observations and ranks verified designs. All stored blueprints contain block states.
"""
from __future__ import annotations

import itertools
import json
import math
import re
import secrets
import sqlite3
import time
import zlib
from contextlib import closing, contextmanager
from pathlib import Path


def _obj(props, *required):
    return {"type": "object", "properties": props, "required": list(required), "additionalProperties": False}


def _int(low, high):
    return {"type": "integer", "minimum": low, "maximum": high}


def _str(length=512):
    return {"type": "string", "minLength": 1, "maxLength": length}


def _list(item, high, low=0):
    return {"type": "array", "items": item, "minItems": low, "maxItems": high}


def _choice(*items):
    return {"type": "string", "enum": list(items)}


def _tool(name, description, schema):
    return {"name": name, "description": description, "inputSchema": schema}


_BOOL = {"type": "boolean"}
_POS = _list(_int(-48, 79), 3, 3)
_BOX = {"min": _POS, "max": _POS}
_TICK = _int(0, 1200)
_ID = _int(1, 2 ** 63 - 1)
_CHECK = _obj({
    "tick": _TICK, "through": _TICK, "pos": _POS, "block": _str(128), "state": _str(),
    "power": _int(0, 15), "bestNeighborSignal": _int(0, 15),
    "properties": {"type": "object", "minProperties": 1, "maxProperties": 32,
                   "additionalProperties": _str(64)},
}, "tick", "pos")
_INPUT = _obj({"tick": _TICK, "pos": _POS, "on": _BOOL}, "tick", "pos")
_SCENARIO = _obj({
    **_BOX, "ticks": _TICK, "inputs": _list(_INPUT, 512), "checks": _list(_CHECK, 256, 1),
    "integrity": _list(_POS, 64), "repeats": _int(1, 20),
    "reload": _BOOL, "timeoutSeconds": _int(1, 300),
}, "min", "max", "ticks", "checks")
_TEST = {"objective": _str(200), "scenario": _SCENARIO}
_BLOCK = _obj({"pos": _POS, "state": _str()}, "pos", "state")
_VARIANT = _obj({"name": _str(80), "blocks": _list(_BLOCK, 8192, 1)}, "name", "blocks")
_SECTIONS = ("summary", "scenario", "blueprint", "trace")
TOOLS = [
    _tool("run_test", "Snapshot the selected box and test the circuit in Minecraft. Inputs precede "
          "samples at each tick 0..ticks. Check through is inclusive. Match block ID, exact state, "
          "string properties, power or bestNeighborSignal. Optional reload before each trial. "
          "Restores the box and leaves the game frozen.", _obj(_TEST, "objective", "scenario")),
    _tool("replay_test", "Repeat a stored scenario on the current machine at its original coordinates. "
          "For regression after repairs. Leaves the game frozen.", _obj({"id": _ID}, "id")),
    _tool("optimize", "Benchmark the current circuit and independent candidate patches. Tune up to "
          "three repeater delays automatically. attempts includes baseline. apply=false keeps original. "
          "Only an all-pass winner may be applied. Leaves game frozen.",
          _obj({**_TEST, "variants": _list(_VARIANT, 15), "tune": _list(_POS, 3),
                "attempts": _int(1, 16), "metric": _choice("blocks", "volume", "latency"), "apply": _BOOL},
               "objective", "scenario")),
    _tool("memory_search", "Search local test results and reusable components, newest first. "
          "Includes pending recoveries. Works offline.",
          _obj({"query": _str(160), "verified": _BOOL, "kind": _choice("test", "component"),
                "version": _str(50), "limit": _int(1, 50), "before": _ID})),
    _tool("memory_get", "Read one local record. Large sections are paged. Trace rows are "
          "[trial,tick,probeIndex,sample] for the initial frame and later changes only. Works offline.",
          _obj({"id": _ID, "section": _choice(*_SECTIONS), "offset": _int(0, 65536),
                "limit": _int(1, 512)}, "id")),
    _tool("remember_component", "Store a reusable, unverified block-state blueprint for a selected "
          "box. No inventory data or pending ticks.", _obj({"objective": _str(200), **_BOX},
                                                         "objective", "min", "max")),
    _tool("reuse_design", "Copy a recorded blueprint into the lab at dest (default original min). "
          "Skips air unless replace=true. Max 8192 edits. Block states only. Run tests again after building.",
          _obj({"id": _ID, "dest": _POS, "replace": _BOOL}, "id")),
    _tool("recover_experiment", "Restore the original checkpoint of an interrupted experiment. "
          "Uses the recovery token shown by memory_search. Overwrites its saved box and freezes.",
          _obj({"token": _str(32)}, "token")),
]


def _validate(value, spec, path="arguments"):
    kind = spec["type"]
    if type(value) is not {"object": dict, "array": list, "string": str, "integer": int, "boolean": bool}[kind]:
        raise ValueError(f"{path} must be {kind}")
    if kind == "object":
        missing = set(spec.get("required", [])) - set(value)
        if missing:
            raise ValueError(f"{path} missing {sorted(missing)}")
        if not spec.get("minProperties", 0) <= len(value) <= spec.get("maxProperties", 64):
            raise ValueError(f"{path} has invalid number of properties")
        for key, item in value.items():
            sub = spec.get("properties", {}).get(key, spec["additionalProperties"])
            if not sub or not isinstance(key, str) or len(key) > 100:
                raise ValueError(f"Unknown {path} key {key!r}")
            _validate(item, sub, f"{path}.{key}")
    elif kind == "array":
        if not spec["minItems"] <= len(value) <= spec["maxItems"]:
            raise ValueError(f"{path} must have {spec['minItems']}..{spec['maxItems']} entries")
        for i, item in enumerate(value):
            _validate(item, spec["items"], f"{path}[{i}]")
    elif kind == "integer" and not spec["minimum"] <= value <= spec["maximum"]:
        raise ValueError(f"{path} must be between {spec['minimum']} and {spec['maximum']}")
    elif kind == "string":
        if "enum" in spec and value not in spec["enum"]:
            raise ValueError(f"{path} must be one of {spec['enum']}")
        if not value.strip() or len(value) > spec.get("maxLength", 512):
            raise ValueError(f"Invalid text for {path}")


def _shape(box):
    low, high = box["min"], box["max"]
    if not all(a <= b <= c <= d for a, b, c, d in zip((-48, 16, -48), low, high, (47, 79, 47))):
        raise ValueError("Box must lie inside the lab and min must precede max on each axis")
    shape = [b - a + 1 for a, b in zip(low, high)]
    if math.prod(shape) > 32768:
        raise ValueError("Test box exceeds 32768 cells")
    return shape


def _inside(box, pos):
    if not all(a <= b <= c for a, b, c in zip(box["min"], pos, box["max"])):
        raise ValueError(f"{pos} lies outside the recovery box")


def _parse(state):
    block, _, tail = state.partition("[")
    if ":" not in block:
        block = "minecraft:" + block
    return block, dict(pair.split("=", 1) for pair in tail.rstrip("]").split(",") if pair)


def _cells(scan, dest=None):
    """Expand x, then z, then y while bounding untrusted run lengths before iteration."""
    dx, dy, dz = _shape(scan)
    x, y, z = dest if dest is not None else scan["min"]
    total, i = dx * dy * dz, 0
    for length, index in scan["runs"]:
        if length < 1 or i + length > total or not 0 <= index < len(scan["palette"]):
            raise RuntimeError("Invalid scan run")
        state = scan["palette"][index]
        for _ in range(length):
            yield (x + i % dx, y + i // (dx * dz), z + (i // dx) % dz), state
            i += 1
    if i != total:
        raise RuntimeError("Incomplete scan")


def _air(state):
    return state.split("[", 1)[0].removeprefix("minecraft:") in {"air", "cave_air", "void_air"}


def _metrics(layout):
    blocks = [p for p, s in layout.items() if not _air(s)]
    size = [max(a) - min(a) + 1 for a in zip(*blocks)] if blocks else [0, 0, 0]
    return {"blocks": len(blocks), "dimensions": size, "volume": math.prod(size)}


def _matches(check, observed):
    state = observed["state"]
    block, props = _parse(state)
    return (("block" not in check or _parse(check["block"])[0] == block)
            and all(observed[key] == check[key] for key in ("state", "power", "bestNeighborSignal") if key in check)
            and all(props.get(k) == v for k, v in check.get("properties", {}).items()))


def _plan(args, optimizing):
    case = args["scenario"]
    _shape(case)
    inputs, checks = case.get("inputs", []), case["checks"]
    frames = case["ticks"] + 1
    probes = {}
    for action in inputs + checks:
        _inside(case, action["pos"])
        probes[tuple(action["pos"])] = None
        if not action["tick"] <= action.get("through", action["tick"]) < frames:
            raise ValueError("Ticks must satisfy 0 <= tick <= through <= scenario.ticks")
    for check in checks:
        if not set(check).intersection(("state", "block", "power", "bestNeighborSignal", "properties")):
            raise ValueError("Each check must specify an expectation")
        if "[" in check.get("block", ""):
            raise ValueError("Use block for an ID only and properties or state for block settings")
    for pos in case.get("integrity", []):
        _inside(case, pos)
        probes[tuple(pos)] = None
    if len(probes) > 64:
        raise ValueError("At most 64 distinct input, output and integrity positions")
    for variant in args.get("variants", []):
        for block in variant["blocks"]:
            _inside(case, block["pos"])
    for pos in args.get("tune", []):
        _inside(case, pos)
    if len(set(map(tuple, args.get("tune", [])))) != len(args.get("tune", [])):
        raise ValueError("Duplicate tuning position")
    attempts = args.get("attempts", 8) if optimizing else 1
    if args.get("variants") and not args.get("tune"):
        attempts = min(attempts, 1 + len(args["variants"]))
    if attempts * frames * case.get("repeats", 1) > 2400:
        raise ValueError("Maximum 2400 sample frames across the entire experiment")
    return list(probes), attempts


def _candidates(args, layout, attempts):
    """Each variant is applied to the baseline independently, including delay changes."""
    variants = list(args.get("variants", []))
    if attempts == 1:
        return []
    positions = list(map(tuple, args.get("tune", [])))
    if not positions and not variants:
        positions = [p for p, s in layout.items() if _parse(s)[0] == "minecraft:repeater"][:3]
        if not positions:
            raise ValueError("Provide candidate patches or a box containing at least one repeater")
    if positions:
        current = []
        for pos in positions:
            block, props = _parse(layout[pos])
            if block != "minecraft:repeater" or "delay" not in props:
                raise ValueError(f"Cannot tune {pos}, expected a repeater")
            current.append(int(props["delay"]))
        # Smaller deviations first, so an early attempt bound explores local repairs.
        combos = itertools.product(range(1, 5), repeat=len(positions))
        for delays in sorted(combos, key=lambda ds: sum(abs(x-y) for x, y in zip(ds, current))):
            changes = [{"pos": list(p), "state": re.sub(r"\bdelay=\d+", f"delay={d}", layout[p])}
                       for p, d, old in zip(positions, delays, current) if d != old]
            if changes:
                variants.append({"name": "delays " + ",".join(map(str, delays)), "blocks": changes})
    return variants[:attempts - 1]


def _pack(value):
    raw = json.dumps(value, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    if len(raw) > 12 * 1024 * 1024:
        raise ValueError("Memory record exceeds 12 MiB, use a smaller box or shorter scenario")
    return zlib.compress(raw, 4)


class Memory:
    def __init__(self, root):
        root.mkdir(parents=True, exist_ok=True)
        self.file = root / "experiments.sqlite3"
        with self.db() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS designs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    created TEXT DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
                    objective TEXT NOT NULL, kind TEXT NOT NULL, version TEXT NOT NULL,
                    verified INTEGER NOT NULL, name TEXT NOT NULL, reason TEXT NOT NULL,
                    metrics TEXT NOT NULL, body BLOB NOT NULL
                );
                CREATE TABLE IF NOT EXISTS recovery (
                    token TEXT PRIMARY KEY, objective TEXT NOT NULL, original TEXT NOT NULL,
                    created TEXT DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
                );
            """)

    @contextmanager
    def db(self):
        with closing(sqlite3.connect(self.file, timeout=5)) as con, con:
            con.row_factory = sqlite3.Row
            con.execute("PRAGMA max_page_count = 32768")
            yield con

    def put(self, objective, version, blueprint, report, scenario=None, trace=None):
        kind = "test" if scenario else "component"
        body = _pack({"scenario": scenario, "summary": report, "blueprint": blueprint, "trace": trace or []})
        reason = report.get("reason", "")
        with self.db() as db:
            cursor = db.execute("""
                INSERT INTO designs(objective,kind,version,verified,name,reason,metrics,body)
                VALUES(?,?,?,?,?,?,?,?)
                """, (objective, kind, version, int(report.get("passed", False)), report["name"],
                      reason, json.dumps(report["metrics"]), body))
            return cursor.lastrowid

    def fetch(self, record_id):
        with self.db() as db:
            row = db.execute("SELECT * FROM designs WHERE id=?", (record_id,)).fetchone()
        if not row:
            raise ValueError(f"No design with id {record_id}")
        row = dict(row)
        row["metrics"] = json.loads(row["metrics"])
        row["verified"] = bool(row["verified"])
        body = json.loads(zlib.decompress(row.pop("body")))
        return row, body

    def pending(self):
        with self.db() as db:
            return [dict(row) for row in db.execute("SELECT * FROM recovery")]

    def search(self, args):
        clauses, params = [], []
        for key in ("kind", "version", "verified"):
            if key in args:
                clauses.append(key + "=?")
                params.append(args[key])
        if "before" in args:
            clauses.append("id < ?")
            params.append(args["before"])
        if "query" in args:
            clauses.append("instr(lower(objective||' '||name||' '||reason),lower(?)) > 0")
            params.append(args["query"])
        query = "SELECT id,created,objective,kind,version,verified,name,reason,metrics FROM designs"
        if clauses:
            query += " WHERE " + " AND ".join(clauses)
        with self.db() as db:
            items = [dict(row) for row in db.execute(query + " ORDER BY id DESC LIMIT ?",
                                                    [*params, args.get("limit", 10)])]
        for item in items:
            item["metrics"] = json.loads(item["metrics"])
            item["verified"] = bool(item["verified"])
        return {"items": items, "pending": self.pending()}

    def get(self, args):
        row, data = self.fetch(args["id"])
        section = args.get("section", "summary")
        value = data[section]
        offset, limit = args.get("offset", 0), args.get("limit", 128)
        if section in ("trace", "blueprint"):
            entries = value if section == "trace" else value["runs"]
            page = entries[offset:offset + limit]
            value = page if section == "trace" else {**value, "runs": page}
            row.update(offset=offset, total=len(entries))
            if section == "trace":
                row["probes"] = data["summary"].get("probes", [])
                row["traceDropped"] = sum(t["traceDropped"] for t in data["summary"].get("trials", []))
        return {**row, section: value}


def _trial(call, case, probes, layout, trial, trace, failures, check_time):
    """Monitor every frame under the server lock. Never edit or restore during a trial."""
    controls = list(dict.fromkeys(tuple(i["pos"]) for i in case.get("inputs", [])))
    schedule = {}
    for action in case.get("inputs", []):
        schedule.setdefault(action["tick"], []).append({k: v for k, v in action.items() if k != "tick"})
    checks = case["checks"]
    ids = {tuple(p): _parse(layout[tuple(p)])[0] for p in case.get("integrity", [])}
    previous = {}
    # Capture the last continuous matching interval up to each check deadline.
    matched_from = [None] * len(checks)
    delays, dropped, mismatches = [], 0, 0

    def miss(t, pos, expected, actual):
        nonlocal mismatches
        mismatches += 1
        if len(failures) < 12:
            failures.append({"trial": trial, "tick": t, "pos": list(pos),
                             "expected": expected, "observed": actual})

    call("test_begin", {"inputs": list(map(list, controls))})
    try:
        start = call("status", {})["tick"]
        for t in range(case["ticks"] + 1):
            check_time()
            if t:
                advanced = call("step", {"ticks": 1})
                if advanced["tick"] != start + t:
                    raise RuntimeError(f"Tick drift while stepping to {start + t}")
            for action in schedule.get(t, ()):
                check_time()
                call("input", action)
            frame = call("sample", {"positions": list(map(list, probes))})
            if frame["tick"] != start + t or len(frame["values"]) != len(probes):
                raise RuntimeError(f"Incomplete or out-of-order sample at tick {t}")
            now = dict(zip(probes, frame["values"]))
            for i, (pos, value) in enumerate(now.items()):
                if previous.get(pos) != value:
                    if len(trace) < 4096:
                        trace.append([trial, t, i, value])
                    else:
                        dropped += 1
                if pos in ids and ids[pos] != _parse(value["state"])[0]:
                    miss(t, pos, {"integrity": ids[pos]}, value)
            for i, check in enumerate(checks):
                if t > check.get("through", check["tick"]):
                    continue
                pos = tuple(check["pos"])
                good = _matches(check, now[pos])
                if not good:
                    matched_from[i] = None
                    if t >= check["tick"]:
                        miss(t, pos, check, now[pos])
                elif matched_from[i] is None:
                    matched_from[i] = t
                if t == check["tick"] and good:
                    last = max((x for x in schedule if x <= t), default=0)
                    delays.append(max(0, matched_from[i] - last))
            previous = now
        check_time()
    finally:
        call("test_end", {})
    return {"startTick": start, "frames": case["ticks"] + 1, "mismatches": mismatches,
            "traceDropped": dropped, "latency": max(delays, default=0)}


def _diagnosis(failures, trace, probes):
    """Classifications are hypotheses. Keep them separate from sampled values."""
    result = []
    for item in failures:
        trial, tick, pos = item["trial"], item["tick"], item["pos"]
        expected = item["expected"]
        if "integrity" in expected:
            desc = "Unexpected component removal, replacement or movement"
        elif "reloadState" in expected:
            desc = "Block or block entity changed across reload"
        elif "pending" in expected:
            desc = "Pending update order or contents changed across reload"
        else:
            index = probes.index(tuple(pos))
            other = [t for k, t, j, sample in trace if k == trial and j == index and _matches(expected, sample)]
            if any(t < tick for t in other) and any(t > tick for t in other):
                desc = "Possible transient pulse or dropout"
            elif any(t > tick for t in other):
                desc = "Possible late transition"
            elif any(t < tick for t in other):
                desc = "Possible early transition or insufficient hold time"
            else:
                desc = "No matching sample in the retained trace"
        hint = {"pos": pos, "inference": desc}
        if hint not in result:
            result.append(hint)
    return result


class Engine:
    """The caller serializes writers across entire execute() calls."""
    def __init__(self, root: Path, call):
        self.memory = Memory(Path(root))
        self.call = call

    def execute(self, name, args):
        spec = next((tool["inputSchema"] for tool in TOOLS if tool["name"] == name), None)
        if not spec:
            raise ValueError(f"Unknown experiment tool {name}")
        _validate(args, spec)
        if name == "memory_search":
            return self.memory.search(args)
        if name == "memory_get":
            return self.memory.get(args)
        if name == "recover_experiment":
            return self._recover(args["token"])
        if name == "remember_component":
            box = {k: args[k] for k in _BOX}
            _shape(box)
            version = self.call("status", {})["version"]
            scan = self.call("scan", box)
            metrics = _metrics(dict(_cells(scan)))
            key = self.memory.put(args["objective"], version, scan, {"name": "component", "metrics": metrics})
            return {"id": key, "metrics": metrics, "verified": False}
        if self.memory.pending():
            raise RuntimeError("Interrupted experiment. Inspect memory_search.pending and recover_experiment first.")
        if name in ("reuse_design", "replay_test"):
            info, data = self.memory.fetch(args["id"])
            if info["version"] != self.call("status", {})["version"]:
                raise ValueError(f"Stored design requires Minecraft {info['version']}")
            if name == "reuse_design":
                return self._reuse(args, data["blueprint"])
            if not data["scenario"]:
                raise ValueError("A component has no recorded test")
            args = {"objective": info["objective"], "scenario": data["scenario"]}
            _validate(args, _obj(_TEST, "objective", "scenario"))
            return {**self._run(args, False), "replayed": info["id"]}
        return self._run(args, name == "optimize")

    def _reuse(self, args, scan):
        dest = args.get("dest", scan["min"])
        box = {"min": dest, "max": [a + b - 1 for a, b in zip(dest, _shape(scan))]}
        _shape(box)
        blocks = [{"pos": list(p), "state": s} for p, s in _cells(scan, dest)
                  if args.get("replace") or not _air(s)]
        if not 1 <= len(blocks) <= 8192:
            raise ValueError("Reuse requires 1..8192 edits. Store a smaller component or adjust replace.")
        result = self.call("build", {"blocks": blocks})
        return {"id": args["id"], **box, "build": result, "verifiedAtDestination": False}

    def _cleanup(self, token):
        with self.memory.db() as db:
            db.execute("DELETE FROM recovery WHERE token=?", (token,))
        # Only drop our own generated temporary names. A cleanup error is visible
        # separately so a committed design never appears to need rollback.
        names = [f"tmp_{token}_{key}" for key in ("base", "candidate", "best")]
        try:
            present = self.call("checkpoints", {})["names"]
            for name in names:
                if name in present:
                    self.call("drop_checkpoint", {"name": name})
        except Exception as exc:
            return {"cleanupWarning": str(exc), "checkTemporaryNames": names}
        return {}

    def _recover(self, token):
        entry = next((r for r in self.memory.pending() if r["token"] == token), None)
        if entry is None:
            raise ValueError("Unknown recovery token")
        self.call("freeze", {})
        self._restore(entry["original"])
        return {"restored": entry["original"], **self._cleanup(token)}

    def _restore(self, name):
        self.call("restore", {"name": name})
        comparison = self.call("compare", {"name": name})
        if comparison["changed"] or comparison["pendingChanged"]:
            raise RuntimeError("Restored blocks, block entities or pending updates differ from the checkpoint")

    def _run(self, args, optimizing):
        probes, attempts = _plan(args, optimizing)
        case = args["scenario"]
        box = {k: case[k] for k in _BOX}
        deadline = time.monotonic() + case.get("timeoutSeconds", 240)
        objective = args["objective"]
        version = self.call("status", {})["version"]
        self.call("freeze", {})
        baseline = self.call("scan", box)
        initial = dict(_cells(baseline))
        candidates = [{"name": "baseline"}] + _candidates(args, initial, attempts)
        metric = args.get("metric", "blocks")
        token = secrets.token_hex(8)
        base, trial, winner = [f"tmp_{token}_{k}" for k in ("base", "candidate", "best")]
        self.call("checkpoint", {**box, "name": base})
        try:
            with self.memory.db() as db:
                db.execute("INSERT INTO recovery(token, objective, original) VALUES(?,?,?)",
                           (token, objective, base))
        except Exception:
            self.call("drop_checkpoint", {"name": base})
            raise

        def check_time():
            if time.monotonic() > deadline:
                raise TimeoutError("Experiment timeout exceeded")

        def checkpoint(name):
            self.call("checkpoint", {**box, "name": name, "overwrite": True})

        def progress(operation, attempt, fraction):
            count = sum(int(r["passed"]) for r in results)
            self.call("progress", {"objective": objective, "operation": operation, "attempt": attempt,
                                   "passed": count, "failed": len(results) - count, "progress": fraction})

        results, best = [], None
        try:
            for i, variant in enumerate(candidates, 1):
                fraction = (i - 1) / len(candidates)
                progress("Preparing " + variant["name"], i, fraction)
                check_time()
                if i == 1:
                    snapshot, scan, layout = base, baseline, initial
                else:
                    self._restore(base)
                    self.call("build", {"blocks": variant["blocks"]})
                    checkpoint(trial)
                    snapshot = trial
                    scan = self.call("scan", box)
                    layout = dict(_cells(scan))
                trace, failures, trials = [], [], []
                started = time.monotonic()
                try:
                    for run in range(1, case.get("repeats", 1) + 1):
                        if run > 1:
                            self._restore(snapshot)
                        check_time()
                        progress(f"Testing {variant['name']} / {run}", i,
                                 fraction + (run - 1) / (len(candidates) * case.get("repeats", 1)))
                        reload_count = 0
                        if case.get("reload"):
                            self.call("reload", {})
                            if not self.call("status", {})["frozen"]:
                                raise RuntimeError("Lab did not remain frozen after reload")
                            diff = self.call("compare", {"name": snapshot})
                            reload_count = diff["changed"] + int(diff["pendingChanged"])
                            for change in diff["changes"][:12 - len(failures)]:
                                failures.append({"trial": run, "tick": 0, "pos": change["pos"],
                                                 "expected": {"reloadState": change["before"]},
                                                 "observed": {"state": change["after"],
                                                              "entityChanged": change["entityChanged"]}})
                            if diff["pendingChanged"] and len(failures) < 12:
                                failures.append({"trial": run, "tick": 0, "pos": None,
                                                 "expected": {"pending": "unchanged"},
                                                 "observed": {"pendingChanged": True}})
                        observation = _trial(self.call, case, probes, layout, run, trace, failures, check_time)
                        observation["reloadChanges"] = reload_count
                        trials.append(observation)
                except Exception as exc:
                    self.memory.put(objective, version, scan, {"name": variant["name"], "passed": False,
                                    "metrics": _metrics(layout), "trials": trials, "failures": failures,
                                    "reason": f"Interrupted: {type(exc).__name__}: {str(exc)[:180]}",
                                    "probes": list(map(list, probes))}, case, trace)
                    raise
                metrics = {**_metrics(layout), "latency": max(r["latency"] for r in trials),
                           "wallMs": round((time.monotonic() - started) * 1000)}
                bad = sum(r["mismatches"] + r["reloadChanges"] for r in trials)
                hints = _diagnosis(failures, trace, probes)
                reason = "" if not bad else f"{bad} mismatches, first at tick {failures[0]['tick']}"
                report = {"name": variant["name"], "passed": not bad, "reason": reason, "metrics": metrics,
                          "trials": trials, "failures": failures, "inferred": hints,
                          "probes": list(map(list, probes)), "attempt": i}
                record_id = self.memory.put(objective, version, scan, report, case, trace)
                result = {"id": record_id, "name": variant["name"], "passed": not bad, "metrics": metrics,
                          "reason": reason, "mismatches": bad}
                if failures:
                    result.update(firstFailure=failures[0], inferred=hints[:2])
                results.append(result)
                if not bad and (best is None or best["metrics"][metric] > metrics[metric]):
                    best = result
                    if i > 1 and args.get("apply"):
                        self._restore(snapshot)
                        checkpoint(winner)
            apply = bool(args.get("apply") and best and best is not results[0])
            if apply:
                self._restore(winner)
            else:
                self._restore(base)
            progress("Applied verified design" if apply else "Restored original", len(results), 1.0)
        except BaseException as exc:
            try:
                self._recover(token)
            except Exception as restore_error:
                raise RuntimeError(f"{exc}. Recovery pending. Original checkpoint {base}. "
                                   f"Run recover_experiment with token {token} after reconnecting or "
                                   f"resetting emergency stop. Recovery error: {restore_error}") from exc
            raise
        cleanup = self._cleanup(token)
        if not optimizing:
            return {**results[0], "trials": trials, "restored": True, **cleanup}
        return {"passed": best is not None, "id": best["id"] if best else None, "metric": metric,
                "applied": apply, "attempts": results, "restored": not apply, **cleanup}

