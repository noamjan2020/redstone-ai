"""Process-safe procedural construction and checkpoint history for the Creative lab."""
from __future__ import annotations

import json
import itertools
import secrets
import sqlite3
import threading
import time
import zlib
from contextlib import closing
from pathlib import Path

import fastjsonschema

from .geometry import Compiler, SHAPES, box_of, require, tiles
from .link import exclusive

# construct takes the cross-process writer lock in the worker, including when asynchronous.
CONTROL = {"construct", "build_control", "build_status", "builder_guide"}


def _obj(props, *required):
    return {"type": "object", "properties": props, "required": list(required), "additionalProperties": False}


def _num(a, b, kind="integer"):
    return {"type": kind, "minimum": a, "maximum": b}


def _enum(*items):
    return {"type": "string", "enum": list(items)}


def _arr(item, hi, lo=1):
    return {"type": "array", "minItems": lo, "maxItems": hi, "items": item}


def _tool(name, help_text, schema):
    return {"name": name, "description": help_text, "inputSchema": schema}


_BOOL = {"type": "boolean"}
_STATE = {"type": "string", "minLength": 1, "maxLength": 512}
_POS = _arr(_num(-192, 192), 3, 3)
_BLOCK = _obj({"pos": _POS, "state": _STATE}, "pos", "state")
_NAME = {"type": "string", "minLength": 1, "maxLength": 96}
_BOX = {"min": _POS, "max": _POS}
_SEED = _num(-2147483648, 2147483647)
_ID = _num(1, 2**53-1)
_SPEED = _num(1, 4096)
_OP = _obj({
    "shape": _enum(*SHAPES), **_BOX, "pos": _POS, "state": _STATE, "match": _STATE, "name": _NAME,
    "points": _arr(_POS, 128, 2), "blocks": _arr(_BLOCK, 8192),
    "palette": _arr({"oneOf": [_STATE, _obj({"state": _STATE, "weight": _num(.001, 10000, "number")}, "state")]}, 64),
    "texture": _enum("weighted", "noise", "gradient", "pattern"), "period": _num(1, 96),
    "gradientAxis": _enum("x", "y", "z"), "dither": _num(0, 1, "number"),
    "axis": _enum("x", "y", "z"), "seed": _SEED, "hollow": _BOOL, "thickness": _num(1, 32),
    "curve": _BOOL, "width": _num(1, 32), "depth": _num(1, 32), "height": _num(1, 64),
    "profile": _enum("round", "gable"), "core": _STATE, "leaves": _STATE, "under": _STATE,
    "reverse": _BOOL, "density": _num(0, 1, "number"), "passes": _num(1, 12),
    "dest": _POS, "rotation": {"type": "integer", "enum": [0, 90, 180, 270]},
    "mirror": _enum("none", "x", "z"), "includeAir": _BOOL, "detail": _BOOL, "scale": _num(1, 8),
    "repeat": _obj({"count": _num(1, 128), "offset": _POS}, "count", "offset"),
    "symmetry": _enum("none", "x", "z", "both"),
}, "shape")
_RECIPE = _obj({
    **_BOX, "operations": _arr(_OP, 2048), "objective": {"type": "string", "minLength": 1, "maxLength": 180},
    "components": {"type": "object", "maxProperties": 128, "additionalProperties": _arr(_BLOCK, 8192)},
    "mode": _enum("fast", "quality", "master", "live"), "seed": _SEED, "overwrite": _BOOL, "preview": _BOOL,
    "speed": _SPEED, "background": _BOOL, "limit": _num(1, 200000), "batchSize": _num(1, 2048),
    "timeoutSeconds": _num(5, 7200), "settleTicks": _num(0, 20), "strict": _BOOL, "plan_id": _ID,
}, "min", "max", "operations")
TOOLS = [
    _tool("builder_guide", "List procedural shapes, required parameters, palettes, modes and examples. Offline.",
          _obj({})),
    _tool("construct", "Construct a bounded recipe in the lab. Choose a style plan before major work. "
          "Call builder_guide for shapes. preview=true reads without edits. overwrite=false protects occupied cells. "
          "Uses tiled recovery snapshots and leaves simulation frozen. Live mode returns a job id for build_status. "
          "Quality and master modes require visual review after construction.", _RECIPE),
    _tool("build_status", "Read one construction job by id or list recent jobs, progress and inspection guidance.",
          _obj({"id": _ID, "limit": _num(1, 32)})),
    _tool("build_control", "Pause, resume, cancel with rollback, or adjust live speed in blocks per second. "
          "Requests take effect at the next safe batch boundary. Confirm via build_status.",
          _obj({"id": _ID, "action": _enum("pause", "resume", "cancel", "speed"), "speed": _SPEED},
               "id", "action")),
    _tool("build_history", "Undo or redo a complete job after checking for later edits, retrieve its recipe, "
          "or recover a stopped job. confirm=true required to recover or permanently forget job snapshots.",
          _obj({"id": _ID, "action": _enum("undo", "redo", "recover", "recipe", "forget"),
                "confirm": _BOOL}, "id", "action")),
]
_VALIDATORS = {t["name"]: fastjsonschema.compile(t["inputSchema"], use_default=False) for t in TOOLS}
_BATCH_SIZE = {"fast": 1536, "quality": 1024, "master": 640, "live": 512}
_REVIEW = {
    "fast": ["Check a framed exterior view and any placement mismatches."],
    "quality": ["Compare street, side and aerial views.", "Walk the entrance and rooms at player height.",
                "Check night lighting and retest nearby mechanisms.", "Capture a second revision after repairs."],
    "master": ["Archive the silhouette. Compare alternative roof and facade designs from identical angles.",
               "Review a full orbit and close-ups of joints, windows, thresholds and corners.",
               "Walk each floor and verify stair clearance, circulation, lighting and landscaping.",
               "Compare day and night frames, test mechanisms, then save the best reviewed revision."],
    "live": ["Use a free camera, orbit or cinematic walkthrough while watching.",
             "Check the completed build from ground level and above."],
}
_GUIDE = {
    "requiredByShape": SHAPES,
    "coordinates": "Absolute inclusive lab coordinates. Operations overlay earlier ones. Later edits win.",
    "mode": _REVIEW, "materials": "state or palette of strings / {state,weight}. texture=weighted, noise, "
    "gradient or pattern. period controls scale. gradientAxis=x/y/z. seed fixes variation.",
    "defaults": "Quality mode, no overwrite, 65536 planned cells, 64 live blocks/s. Use preview=true first.",
    "modifiers": "hollow, thickness, axis, profile=round/gable, repeat={count,offset}, symmetry=x/z/both. "
    "copy, scale and component support rotation=0/90/180/270 clockwise after mirror=x/z.",
    "example": {"min": [-6, 24, -6], "max": [6, 36, 6], "preview": True, "operations": [
        {"shape": "box", "min": [-5, 24, -5], "max": [5, 30, 5], "hollow": True,
         "palette": ["stone_bricks", "mossy_stone_bricks"], "texture": "noise"},
        {"shape": "roof", "min": [-6, 31, -6], "max": [6, 36, 6], "state": "spruce_planks", "axis": "z"},
        {"shape": "box", "min": [0, 25, -5], "max": [0, 27, -5], "state": "air"}]},
    "details": "See docs/builder.md for the full recipe language, safety limits and live controls.",
}


def _db(root):
    root = Path(root)
    root.mkdir(exist_ok=True, parents=True)
    con = sqlite3.connect(root / "builder.sqlite3", isolation_level=None, timeout=5)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA max_page_count = 16384")
    con.execute("""CREATE TABLE IF NOT EXISTS jobs (
        id INTEGER PRIMARY KEY AUTOINCREMENT, objective TEXT, mode TEXT, plan_id INTEGER,
        stage TEXT, command TEXT DEFAULT 'run', speed INTEGER, done INTEGER DEFAULT 0, total INTEGER DEFAULT 0,
        updated INTEGER, recipe BLOB, snapshots TEXT DEFAULT '[]', result TEXT DEFAULT '{}',
        error TEXT, revert TEXT DEFAULT 'before'
    )""")
    return con


_ACTIVE = {"planning", "saving", "building", "paused", "checking", "archiving"}
_UNFINISHED = _ACTIVE | {"rolling_back", "recovery_required", "undoing", "redoing"}


def _fetch(db, key):
    row = db.execute("SELECT * FROM jobs WHERE id=?", (key,)).fetchone()
    require(row is not None, "No such construction job")
    return row


def _update(db, key, **fields):
    fields["updated"] = int(time.time())
    columns = ",".join(k+"=?" for k in fields)
    db.execute("UPDATE jobs SET "+columns+" WHERE id=?", [*fields.values(), key])


def _summary(row, full=True):
    out = {k: row[k] for k in ("id", "objective", "mode", "plan_id", "stage", "command", "speed",
                               "done", "total", "updated", "error")}
    if full:
        out.update(json.loads(row["result"]))
        out["snapshots"] = json.loads(row["snapshots"])
    return out


def _controls(db, args):
    key = args["id"]
    action = args["action"]
    db.execute("BEGIN IMMEDIATE")
    job = _fetch(db, key)
    require(job["stage"] in _ACTIVE and job["command"] != "cancel", "Job cannot accept more commands")
    if action == "speed":
        require(job["mode"] == "live" and "speed" in args, "A live job and speed are required")
        _update(db, key, speed=args["speed"])
    else:
        _update(db, key, command="run" if action == "resume" else action)
    db.commit()
    return _summary(_fetch(db, key), False)


def _restore(call, records, side):
    for tile in records:
        call("restore", {"name": tile[side]})
    _compare(call, records, side)


def _compare(call, records, side):
    for tile in records:
        diff = call("compare", {"name": tile[side]})
        if diff["changed"] or diff["pendingChanged"]:
            raise RuntimeError(f"World differs from {tile[side]}. Inspect later changes before restoring.")


def _discard(call, records):
    existing = set(call("checkpoints", {})["names"])
    for tile in records:
        for side in ("before", "after"):
            name = tile[side]
            require(name.startswith("tmp_raib_"), "Unrecognized builder checkpoint")
            if name in existing:
                call("drop_checkpoint", {"name": name})


def _history(db, call, args):
    key, action = args["id"], args["action"]
    row = _fetch(db, key)
    records = json.loads(row["snapshots"])
    if action == "recipe":
        return {"id": key, "recipe": json.loads(zlib.decompress(row["recipe"]))}
    if action == "forget":
        require(args.get("confirm") and row["stage"] not in _UNFINISHED,
                "Only finished jobs can be forgotten with confirm=true")
        if records:
            _discard(call, records)
        db.execute("DELETE FROM jobs WHERE id=?", (key,))
        return {"forgotten": key}
    if action == "recover":
        require(args.get("confirm") and row["stage"] in _UNFINISHED,
                "Use recover with confirm=true only on an interrupted job")
        if row["stage"] in ("planning", "saving"):
            # No block write can occur before every pre-edit snapshot is durable.
            if records:
                _discard(call, records)
            _update(db, key, stage="cancelled", snapshots="[]")
            return _summary(_fetch(db, key))
        side = row["revert"]
    else:
        require((action == "undo" and row["stage"] in ("complete", "needs_review", "redone")) or
                (action == "redo" and row["stage"] == "undone"), "Invalid undo/redo transition")
        side = "before" if action == "undo" else "after"
    require(records, "No construction snapshots")
    call("freeze", {})
    if action != "recover":
        other = "after" if side == "before" else "before"
        _compare(call, records, other)
        _update(db, key, stage="undoing" if action == "undo" else "redoing", revert=other)
    try:
        _restore(call, records, side)
    except Exception:
        _update(db, key, stage="recovery_required")
        raise
    stage = "undone" if side == "before" else "redone"
    if action == "recover" and side == "before" and row["stage"] != "redoing":
        stage = "recovered"
    _update(db, key, stage=stage, error=None)
    return _summary(_fetch(db, key))


def _phase(state):
    block = state.partition("[")[0]
    if block.removeprefix("minecraft:") == "air":
        return 0
    if "hanging=true" in state or "face=ceiling" in state or block.endswith(("chain", "hanging_sign")):
        return 2
    if block.endswith(("lantern", "button", "lever", "torch", "sign", "ladder", "banner", "_bed", "_door",
                       "_carpet", "_grass", "flower_pot", "rail", "redstone_wire", "redstone", "_plate")):
        return 3
    if block.endswith("water"):
        return 4
    return 1


def _ordered(edits, low):
    """One-cell spare margin for automatic door, bed and chest partners."""
    def order(pair):
        (x, y, z), state = pair
        phase = _phase(state)
        y_tile = (y-low[1])//30
        return (phase, -y_tile if phase in (0, 2) else y_tile, (z-low[2])//30, (x-low[0])//30,
                -y if phase in (0, 2) else y, z, x)
    return sorted(edits.items(), key=order)


class _Cancelled(Exception):
    pass


def _batches(ordered, low, cap):
    def tile_key(entry):
        return tuple((k-a)//30 for k, a in zip(entry[0], low))
    for _, items in itertools.groupby(ordered, tile_key):
        source = list(items)
        i = 0
        while i < len(source):
            batch = source[i:i+cap()]
            i += len(batch)
            yield [{"pos": list(p), "state": s} for p, s in batch]


def _snapshot_tiles(edits, bounds):
    # Enclose requested cells and nearby update recipients within the caller's region.
    return list(tiles(box_of(edits, pad=2, bounds=bounds)))


def _preview(call, args):
    compiler = Compiler(call, args)
    edits, info = compiler.compile()
    return {"preview": True, **info, "writable": not info["conflicts"],
            "checkpointTiles": len(_snapshot_tiles(edits, compiler.bounds)) if edits else 0,
            "plan_id": args.get("plan_id"), "inspection": _REVIEW[args.get("mode", "quality")]}


class _Job:
    def __init__(self, db, key, args, call):
        self.db, self.key, self.args, self.call = db, key, args, call
        self.mode = args.get("mode", "quality")
        self.deadline = time.monotonic() + args.get("timeoutSeconds", 1800)
        self.speed = args.get("speed", 64)
        self.batch_size = args.get("batchSize", _BATCH_SIZE[self.mode])
        self.last_ping = self.last_progress = 0.
        self.records = []
        self.writing = False

    def update(self, **fields):
        _update(self.db, self.key, **fields)

    def guard(self):
        """Check durable commands between batches, including during pacing waits."""
        while True:
            now = time.monotonic()
            if now > self.deadline:
                raise TimeoutError("Construction deadline exceeded")
            row = self.db.execute("SELECT command,speed,stage FROM jobs WHERE id=?", (self.key,)).fetchone()
            self.speed = row["speed"]
            if row["command"] == "cancel":
                raise _Cancelled("Cancelled by operator")
            if row["command"] != "pause":
                if row["stage"] == "paused":
                    self.update(stage=self.previous_stage)
                return
            if row["stage"] not in ("paused", "planning", "saving"):
                self.previous_stage = row["stage"]
                self.update(stage="paused")
            if now-self.last_ping > 1:
                if self.call("status", {}).get("stopped"):
                    raise RuntimeError("Emergency stop latched")
                self.last_ping = now
            time.sleep(.08)

    def progress(self, label, done, total, force=False):
        now = time.monotonic()
        if force or now-self.last_progress > .7:
            self.call("progress", {"objective": self.args.get("objective", "Architectural construction"),
                                   "operation": label, "progress": min(1., done/max(1, total))})
            self.last_progress = now

    def cap(self):
        if self.mode == "live":
            return min(self.batch_size, max(1, self.speed//8))
        return self.batch_size

    def pace(self, count, started):
        if self.mode == "live":
            while time.monotonic()-started < count/self.speed:
                self.guard()
                time.sleep(min(.06, max(0., count/self.speed-(time.monotonic()-started))))

    def save(self, side):
        for tile in self.records:
            self.guard()
            self.call("checkpoint", {**tile["bounds"], "name": tile[side]})

    def run(self):
        self.guard()
        self.call("freeze", {})
        compiler = Compiler(self.call, self.args, self.guard)
        edits, info = compiler.compile()
        info.update(inspection=_REVIEW[self.mode], simulation="frozen")
        self.update(result=json.dumps(info), total=len(edits))
        if info["conflicts"]:
            raise ValueError(f"Occupied cells protected. Inspect preview first. First conflict {info['conflicts'][0]}")
        if not edits:
            self.update(stage="unchanged")
            return
        boxes = _snapshot_tiles(edits, compiler.bounds)
        available = self.call("checkpoints", {})["names"]
        require(len(available) + 2*len(boxes) <= 120,
                "Insufficient recovery slots. Archive old builds or explicitly forget obsolete jobs.")
        token = secrets.token_hex(8)
        self.records = [{"bounds": box, "before": f"tmp_raib_{token}_{i}_b",
                         "after": f"tmp_raib_{token}_{i}_a"} for i, box in enumerate(boxes)]
        self.update(stage="saving", snapshots=json.dumps(self.records))
        self.save("before")
        self.guard()
        self.update(stage="building")
        self.writing = True
        done, changed, batches = 0, 0, 0
        ordered = _ordered(edits, compiler.bounds["min"])
        for blocks in _batches(ordered, compiler.bounds["min"], self.cap):
            self.guard()
            started = time.monotonic()
            area = box_of((b["pos"] for b in blocks), pad=1, bounds=compiler.bounds)
            result = self.call("build", {"blocks": blocks, "mode": "architecture", "bounds": area})
            done += len(blocks)
            changed += result["changed"]
            batches += 1
            self.update(done=done)
            self.progress(f"Building {done}/{len(edits)}", done, len(edits))
            self.pace(len(blocks), started)
        self.guard()
        self.update(stage="checking")
        ticks = self.args.get("settleTicks", 0)
        if ticks:
            self.call("step", {"ticks": ticks})
        # Fast mode still checks every direct edit. Other modes recheck previously matching requests too.
        targets = edits if self.mode == "fast" else compiler.edits
        checked, mismatch_count, issues = 0, 0, []
        entries = list(targets.items())
        for i in range(0, len(entries), 2048):
            self.guard()
            blocks = [{"pos": list(p), "state": s} for p, s in entries[i:i+2048]]
            result = self.call("verify_blocks", {"blocks": blocks})
            require(result["requested"] == len(blocks), "Incomplete block validation reply")
            checked += result["requested"]
            mismatch_count += result["mismatchCount"]
            issues.extend(result["mismatches"][:16-len(issues)])
        info.update(changed=changed, batches=batches, checked=checked, mismatches=issues,
                    mismatchCount=mismatch_count, settleTicks=ticks)
        self.update(stage="archiving", result=json.dumps(info))
        if mismatch_count and self.args.get("strict"):
            raise RuntimeError(f"Strict placement verification found {mismatch_count} mismatches")
        self.save("after")
        self.guard()
        final = "needs_review" if mismatch_count else "complete"
        self.progress("Inspect placement mismatches" if mismatch_count else "Construction complete",
                      done, len(edits), force=True)
        # Serialize final publication with cancellation from another MCP process.
        self.db.execute("BEGIN IMMEDIATE")
        if _fetch(self.db, self.key)["command"] == "cancel":
            self.db.rollback()
            raise _Cancelled("Cancelled before completion")
        self.update(stage=final)
        self.db.commit()

    def failure(self, exc):
        self.db.rollback()
        message = str(exc)[:500] or type(exc).__name__
        if self.writing:
            self.update(stage="rolling_back", error=message)
            try:
                self.call("freeze", {})
                _restore(self.call, self.records, "before")
            except Exception as problem:
                self.update(stage="recovery_required", error=f"{message}. Recovery pending: {str(problem)[:300]}")
                return
        if self.records:
            try:
                _discard(self.call, self.records)
                self.records.clear()
            except Exception as problem:
                message += f". Temporary snapshots retained: {str(problem)[:200]}"
        self.update(stage="cancelled" if isinstance(exc, _Cancelled) else "failed", error=message,
                    snapshots=json.dumps(self.records))


def _construct(root, call, args):
    if args.get("preview"):
        with exclusive():
            return _preview(call, args)
    # Return control to MCP on long jobs, retaining the same process-wide writer lock.
    state = {}
    ready = threading.Event()

    def worker():
        try:
            with exclusive(), closing(_db(root)) as db:
                unfinished = [r["id"] for r in db.execute("SELECT id,stage FROM jobs") if r["stage"] in _UNFINISHED]
                require(not unfinished, f"Recover interrupted construction first: {unfinished}")
                packed = zlib.compress(json.dumps(args, separators=(",", ":")).encode(), 3)
                require(len(packed) <= 2_000_000, "Recipe exceeds archive limit")
                cursor = db.execute("""
                    INSERT INTO jobs(objective,mode,plan_id,stage,speed,updated,recipe)
                    VALUES(?,?,?,'planning',?,?,?)
                """, (args.get("objective", "Architectural construction"), args.get("mode", "quality"),
                      args.get("plan_id"), args.get("speed", 64), int(time.time()), packed))
                state["id"] = key = cursor.lastrowid
                job = _Job(db, key, args, call)
                ready.set()
                try:
                    job.run()
                except Exception as exc:
                    job.failure(exc)
        except Exception as exc:
            state["exception"] = exc
        finally:
            ready.set()

    thread = threading.Thread(target=worker, name="RedstoneAI-Builder", daemon=True)
    thread.start()
    if not ready.wait(10):
        raise RuntimeError("Builder startup delayed. Check build_status before retrying.")
    if not args.get("background", args.get("mode") == "live"):
        thread.join(timeout=25)
    if "exception" in state:
        raise state["exception"]
    with closing(_db(root)) as db:
        return _summary(_fetch(db, state["id"]))


def execute(name, args, call, root):
    """Dispatch from the MCP server. build_history is protected by its outer writer lock."""
    if name not in _VALIDATORS:
        raise ValueError("Unknown construction tool")
    _VALIDATORS[name](args)
    if name == "builder_guide":
        return _GUIDE
    if name == "construct":
        return _construct(root, call, args)
    with closing(_db(root)) as db:
        if name == "build_history":
            return _history(db, call, args)
        if name == "build_control":
            return _controls(db, args)
        if "id" in args:
            return _summary(_fetch(db, args["id"]))
        rows = db.execute("SELECT * FROM jobs ORDER BY id DESC LIMIT ?", (args.get("limit", 8),))
        return {"jobs": [_summary(row, False) for row in rows]}
