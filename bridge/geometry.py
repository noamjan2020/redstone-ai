"""Deterministic geometry compiler for Redstone AI. No world mutations here."""
from __future__ import annotations

import itertools
import math
import re
from collections import Counter

from .engine import _air, _cells, _parse

LAB = {"min": [-48, 16, -48], "max": [47, 79, 47]}
AIR = "minecraft:air"
SHAPES = {
    "block": "pos", "blocks": "blocks", "box": "min max", "fill": "min max",
    "replace": "min max match", "hollow": "min max", "line": "points",
    "bezier": "points", "circle": "min max", "ellipse": "min max",
    "sphere": "min max", "dome": "min max", "cylinder": "min max", "cone": "min max",
    "arch": "min max", "vault": "min max", "roof": "min max", "spiral": "min max",
    "organic": "min max", "polygon": "points", "terrain": "min max", "smooth": "min max",
    "tree": "min max", "vegetation": "min max", "path": "points", "river": "points",
    "waterfall": "points", "cliff": "min max", "copy": "min max dest",
    "scale": "min max dest scale", "component": "name pos",
}
AXES = "xyz"
DEFAULTS = {
    "terrain": "grass_block", "smooth": "grass_block", "cliff": "stone", "vegetation": "short_grass",
    "path": "gravel", "river": "water", "waterfall": "water", "tree": "oak_log", "hollow": AIR,
}
# Repeated transforms belong to the vanilla engine. Python only maps the coordinates.
_DETAIL = re.compile(
    r"(_stairs|_slab|_door|_bed|_trapdoor|_button|_carpet|_sign|_banner|_head|_torch|_gate|_fence|_wall|"
    r"torch|chain|rail|ladder|lantern|chest|lever|redstone_wire|flower_pot|bell|candle|tall_grass|"
    r"sunflower|lilac|peony|rose_bush)$"
)


def require(ok, message):
    if not ok:
        raise ValueError(message)


def number(v, lo, hi, name, whole=False):
    require(type(v) in ((int,) if whole else (int, float)) and lo <= v <= hi,
            f"{name} must be {'an integer ' if whole else ''}in {lo}..{hi}")
    return v


def pos(v):
    require(isinstance(v, (tuple, list)) and len(v) == 3 and all(type(i) is int and abs(i) <= 192 for i in v),
            "Expected a local integer triple [x,y,z]")
    return tuple(v)


def inside(bounds, p):
    return all(a <= k <= b for a, k, b in zip(bounds["min"], p, bounds["max"]))


def extent(box):
    lo, hi = pos(box["min"]), pos(box["max"])
    size = tuple(b-a+1 for a, b in zip(lo, hi))
    require(min(size) > 0 and inside(LAB, lo) and inside(LAB, hi), "Invalid box or outside the Creative lab")
    return size


def box_of(points, pad=0, bounds=LAB):
    points = iter(points)
    low = list(next(points))
    high = low.copy()
    for p in points:
        for k in range(3):
            if p[k] < low[k]:
                low[k] = p[k]
            elif p[k] > high[k]:
                high[k] = p[k]
    return {"min": [max(a, k-pad) for a, k in zip(bounds["min"], low)],
            "max": [min(a, k+pad) for a, k in zip(bounds["max"], high)]}


def tiles(box):
    """Divide an inclusive selection into disjoint boxes of at most 32^3."""
    extent(box)
    for p in itertools.product(*(range(a, b+1, 32) for a, b in zip(box["min"], box["max"]))):
        yield {"min": list(p), "max": [min(a + 31, b) for a, b in zip(p, box["max"])]}


def offset(a, b, n=1):
    return tuple(i+j*n for i, j in zip(a, b))


def _sample(x, y, z, seed):
    # A small integer mixer for spatial variation. Independent of iteration order.
    n = (x*73856093 ^ y*19349663 ^ z*83492791 ^ seed) & 0xffffffff
    n = ((n ^ (n >> 16)) * 0x7feb352d) & 0xffffffff
    n = ((n ^ (n >> 15)) * 0x846ca68b) & 0xffffffff
    return (n ^ (n >> 16)) / 4294967296


def _noise(x, y, z, seed, scale):
    base = [math.floor(v/scale) for v in (x, y, z)]
    tt = [v/scale-k for v, k in zip((x, y, z), base)]
    tx, ty, tz = [t*t*(3-2*t) for t in tt]
    return sum(_sample(base[0]+i, base[1]+j, base[2]+k, seed) *
               (tx if i else 1-tx)*(ty if j else 1-ty)*(tz if k else 1-tz)
               for i, j, k in itertools.product((0, 1), repeat=3))


def _material(s):
    require(type(s) is str and 0 < len(s) <= 512 and re.fullmatch(r"(?:minecraft:)?[a-z0-9_]+(?:\[[a-z0-9_=,]+\])?", s),
            f"Expected vanilla block state, received {str(s)[:90]}")
    return s


def _painter(op, bounds, seed):
    if "palette" not in op:
        state = op.get("state", DEFAULTS.get(op["shape"]))
        if state is None:
            def missing(_):
                raise ValueError(f"{op['shape']} requires state or palette")
            return missing
        state = _material(state)
        return lambda _: state
    choices = op["palette"]
    require(isinstance(choices, list) and 1 <= len(choices) <= 64, "Palette must contain 1..64 states")
    names, weights = [], []
    for choice in choices:
        if isinstance(choice, str):
            choice = {"state": choice}
        require(isinstance(choice, dict) and "state" in choice, "Invalid palette entry")
        names.append(_material(choice["state"]))
        weights.append(number(choice.get("weight", 1), 0.001, 10000, "weight"))
    total = sum(weights)
    thresholds = [k/total for k in itertools.accumulate(weights)]
    method = op.get("texture", "weighted")
    require(method in {"weighted", "gradient", "noise", "pattern"}, "Unknown texture")
    axis = AXES.index(op.get("gradientAxis", "y"))
    period = number(op.get("period", 5), 1, 96, "period", True)
    bottom, top = bounds["min"][axis], bounds["max"][axis]

    def paint(p):
        if method == "pattern":
            return names[((p[axis]-bottom)//op.get("period", 1)) % len(names)]
        if method == "noise":
            t = _noise(*p, seed, period)
        elif method == "gradient":
            u = (p[axis]-bottom) / max(1, top-bottom)
            t = min(1, max(0, u + (_sample(*p, seed)-.5)*op.get("dither", 0)))
        else:
            t = _sample(*p, seed)
        return next((name for name, end in zip(names, thresholds) if t < end), names[-1])
    return paint


def _line(a, b):
    steps = max(1, max(abs(x-y) for x, y in zip(a, b)))
    for n in range(steps+1):
        yield tuple(round(x+(y-x)*n/steps) for x, y in zip(a, b))


def _track(points, curve):
    if curve:
        require(len(points) in (3, 4), "Bezier expects three or four control points")
        samples = []
        for i in range(257):
            t, work = i/256, points[:]
            while len(work) > 1:
                work = [tuple(u*(1-t)+v*t for u, v in zip(a, b)) for a, b in zip(work, work[1:])]
            samples.append(tuple(map(round, work[0])))
        points = samples
    return list(dict.fromkeys(p for a, b in zip(points, points[1:]) for p in _line(a, b)))


def _tube(op, paint):
    shape = op["shape"]
    points = _track([pos(p) for p in op["points"]], shape == "bezier" or op.get("curve", False))
    width = op.get("width", 1)
    radius = width / 2
    horizontal = shape in {"path", "river", "waterfall"}
    # Equal distance ties on even widths extend toward the positive side.
    rng = range(-((width-1)//2), width//2+1)
    middle = (width % 2 == 0) * 0.5
    cross = [(x, y, z) for x, y, z in itertools.product(rng, (0,) if horizontal else rng, rng)
             if (x-middle)**2 + (z-middle)**2 + (0 if horizontal else (y-middle)**2) <= radius**2]
    depth = op.get("depth", 1)
    require(len(points)*len(cross)*depth <= 1_000_000, "Reduce path width, depth or length")
    for p in points:
        for delta in cross:
            x, y, z = offset(p, delta)
            for d in range(depth):
                q = (x, y-d, z)
                yield q, paint(q)
            if "under" in op:
                yield (x, y-depth, z), op["under"]


def _polygon(op, paint):
    points = [pos(p) for p in op["points"]]
    y = points[0][1]
    require(len(points) >= 3 and all(p[1] == y for p in points), "Polygon needs coplanar XZ vertices")
    boundary = set(_track(points+[points[0]], False))
    fill = set(boundary)
    if not op.get("hollow"):
        for z in range(min(p[2] for p in points), max(p[2] for p in points)+1):
            cuts = sorted(x+(a-x)*(z-c)/(b-c) for (x, _, c), (a, _, b)
                          in zip(points, points[1:]+points[:1]) if (c > z) != (b > z))
            for left, right in zip(cuts[::2], cuts[1::2]):
                fill.update((x, y, z) for x in range(math.ceil(left), math.floor(right)+1))
    for x, y, z in sorted(fill):
        for j in range(op.get("height", 1)):
            p = x, y+j, z
            yield p, paint(p)


def _ellipsoid(op, paint, seed):
    shape = op["shape"]
    dx, dy, dz = extent(op)
    low = op["min"]
    half = [dx/2, dy/2, dz/2]
    ctr = [a + r - .5 for a, r in zip(low, half)]
    if shape == "dome":
        half[1], ctr[1] = dy, low[1]
    flat = shape in ("circle", "ellipse")
    axis = AXES.index(op.get("axis", "y"))
    dims = [k for k in range(3) if not flat or k != axis]
    if shape in ("sphere", "circle"):
        require(len({half[k] for k in dims}) == 1, f"{shape} requires equal diameters")
    shell = op.get("hollow", False)
    thickness = op.get("thickness", 1)
    for xyz in itertools.product(range(dx), range(dy), range(dz)):
        if flat and xyz[axis] != 0:
            continue
        p = offset(low, xyz)
        r = half
        chosen = dims
        if shape in ("cone", "cylinder"):
            f = (dy-xyz[1])/dy if shape == "cone" else 1
            r = [max(a*f, .51 if a % 1 else .72) for a in half]
            chosen = (0, 2)
        threshold = 1
        if shape == "organic":
            threshold = (.79 + .21 * (2 * _noise(*p, seed, op.get("period", 5))-1)) ** 2
        if sum(((p[k]-ctr[k])/r[k])**2 for k in chosen) > threshold:
            continue
        if shell and all(r[k] > thickness for k in chosen):
            if sum(((p[k]-ctr[k])/(r[k]-thickness))**2 for k in chosen) <= threshold:
                continue
        yield p, paint(p)


def _vault(op, paint):
    # Each span column overlaps its next higher neighbor, closing gaps near the eaves.
    dx, dy, dz = extent(op)
    across_z = op.get("axis", "z") == "z"
    width, depth = (dx, dz) if across_z else (dz, dx)
    radius = width/2
    heights = []
    for i in range(width):
        t = abs((i+.5)/radius - 1)
        h = 1-t if op.get("profile") == "gable" else math.sqrt(1-t*t)
        heights.append(min(dy-1, math.floor(dy*h)))
    thickness = op.get("thickness", 1)
    for i, high in enumerate(heights):
        lower = min(heights[i-1] if i else -1, heights[i+1] if i+1 < width else -1)
        bottom = max(0, min(high - thickness + 1, lower + 1 - (thickness-1)))
        for j in range(depth):
            for y in range(bottom, high+1):
                p = offset(op["min"], (i, y, j) if across_z else (j, y, i))
                state = paint(p)
                if op["shape"] == "roof" and "_stairs" in state and "facing=" not in state:
                    face = ("east" if across_z else "south") if i < radius else ("west" if across_z else "north")
                    state = _facing(state, face)
                yield p, state


def _facing(state, direction):
    block, props = _parse(state)
    props["facing"] = direction
    return block + "[" + ",".join(f"{k}={v}" for k, v in props.items()) + "]"


def _spiral(op, paint):
    dx, dy, dz = extent(op)
    require(min(dx, dz) >= 3, "Spiral footprint must be at least 3 by 3")
    rim = ([(x, 0) for x in range(dx-1)] + [(dx-1, z) for z in range(dz-1)] +
           [(x, dz-1) for x in range(dx-1, 0, -1)] + [(0, z) for z in range(dz-1, 0, -1)])
    if op.get("reverse"):
        rim.reverse()
    faces = {(1, 0): "east", (-1, 0): "west", (0, 1): "south", (0, -1): "north"}
    for y in range(dy):
        x, z = rim[y % len(rim)]
        nx, nz = rim[(y+1) % len(rim)]
        p = offset(op["min"], (x, y, z))
        state = paint(p)
        if "_stairs" in state:
            state = _facing(state, faces[nx-x, nz-z])
        yield p, state
        if "core" in op:
            yield offset(op["min"], (dx//2, y, dz//2)), op["core"]


def _tree(op, paint, seed):
    dx, dy, dz = extent(op)
    require(min(dx, dz) >= 3 and dy >= 4, "Trees need at least 3x4x3")
    low = op["min"]
    x, z = low[0] + (dx-1)//2, low[2] + (dz-1)//2
    height = max(2, int(.68 * dy))
    center = low[1] + height - 1
    crown = op.get("leaves", "oak_leaves[persistent=true]")
    rx, ry, rz = dx/2, dy-height+1, dz/2
    cx, cz = low[0]+rx-.5, low[2]+rz-.5
    for p in itertools.product(*(range(a, b+1) for a, b in zip(low, op["max"]))):
        a, b, c = p
        r = ((a-cx)/rx)**2 + ((b-center)/ry)**2 + ((c-cz)/rz)**2
        if b > low[1] and r <= .76 + .29*_sample(*p, seed):
            yield p, crown
    # Branches overlap the canopy, then the trunk closes each join.
    for i in range(5):
        phase = i*math.tau*.381966 + _sample(x, 0, z, seed)
        tip = (round(cx+rx*.55*math.cos(phase)), center, round(cz+rz*.55*math.sin(phase)))
        for p in _line((x, max(low[1]+1, center-1-i%3), z), tip):
            yield p, paint(p)
    for y in range(low[1], center+1):
        p = x, y, z
        yield p, paint(p)


def _landscape(op, paint, seed, read):
    dx, dy, dz = extent(op)
    shape = op["shape"]
    x0, y0, z0 = op["min"]
    coords = list(itertools.product(range(x0, x0+dx), range(z0, z0+dz)))
    if shape in ("terrain", "cliff"):
        for x, z in coords:
            period = op.get("period", 12)
            broad = _noise(x, 0, z, seed, period)
            detail = _noise(x, 0, z, seed ^ 39, max(1., period/3))
            value = .72*broad + .28*detail
            if shape == "cliff":
                t = (x-x0)/max(1, dx-1) if op.get("axis", "x") == "x" else (z-z0)/max(1, dz-1)
                if op.get("reverse"):
                    t = 1-t
                value = .25*value + .75*min(1, max(0, (t-.45)*9 + (broad-.5)*1.4))
            top = y0 + round((dy-1)*value)
            for y in range(y0, top+1):
                p = x, y, z
                if y == top or shape == "cliff":
                    yield p, paint(p)
                else:
                    yield p, op.get("under", "dirt")
        return
    heights = {
        (x, z): next((y for y in range(y0+dy-1, y0-1, -1) if not _air(read((x, y, z)))), y0-1)
        for x, z in coords
    }
    if shape == "vegetation":
        for (x, z), y in heights.items():
            if y0 <= y < y0+dy-1 and _sample(x, y, z, seed ^ 17) < op.get("density", .22):
                p = x, y+1, z
                yield p, paint(p)
        return
    smooth = heights
    for _ in range(op.get("passes", 1)):
        updated = {}
        for x, z in coords:
            neighbors = [smooth[a, b] for a in range(x-1, x+2) for b in range(z-1, z+2) if (a, b) in smooth]
            updated[x, z] = sum(neighbors)/len(neighbors)
        smooth = updated
    for (x, z), old in heights.items():
        top = round(smooth[x, z])
        if old != top:
            for y in range(top+1, old+1):
                yield (x, y, z), AIR
            for y in range(max(y0, old), top):
                yield (x, y, z), op.get("under", "dirt")
            if top >= y0:
                p = x, top, z
                yield p, paint(p)


def _transform(p, dims, dest, rotation, mirror):
    x, y, z = p
    w, _, d = dims
    if mirror == "x":
        x = w - 1 - x
    if mirror == "z":
        z = d - 1 - z
    for _ in range(rotation//90):
        x, z = d - 1 - z, x
        w, d = d, w
    return offset(dest, (x, y, z))


def _scale(parts, factor, detail):
    """Enlarge wall voxels and retain a single functional copy of paired or attached detail."""
    anchors = []
    for p, s in parts.items():
        if factor > 1 and detail and _DETAIL.search(_parse(s)[0]):
            block, props = _parse(s)
            if props.get("part") == "head" or props.get("half") == "upper" or props.get("type") == "right":
                continue
            q = [v*factor + (factor-1)//2 for v in p]
            q[1] = p[1]*factor
            facing = props.get("facing")
            if "wall_" in block or "ladder" in block or props.get("face") == "wall":
                # Place at the edge nearest the support, opposite its outward face.
                if facing in ("east", "west"):
                    q[0] = p[0]*factor + (factor-1 if facing == "west" else 0)
                if facing in ("south", "north"):
                    q[2] = p[2]*factor + (factor-1 if facing == "north" else 0)
            if props.get("hanging") == "true" or props.get("face") == "ceiling":
                q[1] += factor-1
            anchors.append((tuple(q), s))
        else:
            for delta in itertools.product(range(factor), repeat=3):
                yield tuple(v*factor+w for v, w in zip(p, delta)), s
    yield from anchors


def _state_matches(requested, actual):
    block, props = _parse(requested)
    name, existing = _parse(actual)
    return block == name and all(existing.get(k) == v for k, v in props.items())


def _simple_box(op, paint, read):
    low, high = op["min"], op["max"]
    thickness = op.get("thickness", 1)
    for p in itertools.product(*(range(a, b+1) for a, b in zip(low, high))):
        edge = any(min(k-a, b-k) < thickness for a, k, b in zip(low, p, high))
        if op["shape"] == "hollow":
            if not edge:
                yield p, AIR
        elif op["shape"] == "replace":
            if _state_matches(op["match"], read(p)):
                yield p, paint(p)
        elif not op.get("hollow") or edge:
            yield p, paint(p)


def _unique(states):
    return dict.fromkeys(states)


class Compiler:
    """Read through a per-recipe chunk cache, resolving edits in operation order."""

    def __init__(self, call, args, guard=lambda: None):
        self.call, self.args, self.guard = call, args, guard
        self.bounds = {k: list(args[k]) for k in LAB}
        extent(self.bounds)
        self.seed = args.get("seed", 0)
        self.limit = args.get("limit", 65536)
        self.edits = {}
        self.world, self.state_cache = {}, {}
        self.work = 0
        self.scan_count = 0

    def read(self, p):
        if p in self.edits:
            return self.edits[p]
        return self.existing(p)

    def existing(self, p):
        if p not in self.world:
            self.guard()
            require(inside(LAB, p), "Read outside lab")
            region = self.bounds if inside(self.bounds, p) else LAB
            low = [a + (v-a)//32*32 for v, a in zip(p, region["min"])]
            high = [min(k, a+31) for k, a in zip(region["max"], low)]
            scan = self.call("scan", {"min": low, "max": high})
            self.scan_count += 1
            self.world.update(_cells(scan))
        return self.world[p]

    def transformed(self, states, rotation=0, mirror="none"):
        """Use vanilla transforms even for hidden orientation and handedness properties."""
        states = _unique(states)
        require(len(states) <= 8192, "More than 8192 distinct block states")
        cache = self.state_cache.setdefault((rotation, mirror), {})
        needed = [s for s in states if s not in cache]
        for i in range(0, len(needed), 1024):
            self.guard()
            batch = needed[i:i+1024]
            values = self.call("transform_states", {"states": batch, "rotation": rotation, "mirror": mirror})["states"]
            require(len(values) == len(batch), "Incomplete state transformation")
            cache.update(zip(batch, values))
        return cache

    def _module(self, op):
        shape = op["shape"]
        if shape == "component":
            key = op["name"]
            parts = self.args.get("components", {}).get(key)
            require(parts, f"Unknown component {key}")
            source = {pos(b["pos"]): b["state"] for b in parts}
            require(all(min(p) >= 0 for p in source), "Component coordinates must be nonnegative offsets")
            dims = tuple(max(x)+1 for x in zip(*source))
            dest = op["pos"]
        else:
            dims = extent(op)
            require(math.prod(dims) <= 65536, "Copy source exceeds 65536 cells")
            source = {}
            for p in itertools.product(*(range(n) for n in dims)):
                state = self.read(offset(op["min"], p))
                if op.get("includeAir") or not _air(state):
                    source[p] = state
            dest = op["dest"]
        factor = op.get("scale", 1)
        require(len(source)*factor**3 <= 600000, "Scaled volume exceeds budget")
        rotation, mirror = op.get("rotation", 0), op.get("mirror", "none")
        lookup = self.transformed(source.values(), rotation, mirror) if rotation or mirror != "none" else None
        for p, s in _scale(source, factor, op.get("detail", True)):
            q = _transform(p, tuple(v*factor for v in dims), dest, rotation, mirror)
            yield q, lookup[s] if lookup else s

    def _generate(self, op, seed):
        shape = op["shape"]
        require(shape in SHAPES, f"Unknown shape {shape}")
        for key in SHAPES[shape].split():
            require(key in op, f"{shape} requires {key}")
        if shape == "blocks":
            return ((pos(b["pos"]), b["state"]) for b in op["blocks"])
        if shape in ("copy", "component", "scale"):
            return self._module(op)
        if shape == "block":
            p = pos(op["pos"])
            return [(p, _painter(op, self.bounds, seed)(p))]
        if "points" in SHAPES[shape]:
            require(all(inside(self.bounds, pos(p)) for p in op["points"]), "Point outside build area")
            paint = _painter(op, box_of(op["points"]), seed)
            return _polygon(op, paint) if shape == "polygon" else _tube(op, paint)
        dims = extent(op)
        require(inside(self.bounds, op["min"]) and inside(self.bounds, op["max"]), "Shape outside build area")
        self._charge(math.prod(dims))
        paint = _painter(op, op, seed)
        if shape in ("box", "fill", "replace", "hollow"):
            return _simple_box(op, paint, self.read)
        if shape in ("roof", "arch", "vault"):
            require(op.get("axis", "z") in ("x", "z"), "Use X or Z axis for a roof or arch")
            return _vault(op, paint)
        if shape == "spiral":
            return _spiral(op, paint)
        if shape == "tree":
            return _tree(op, paint, seed)
        if shape in ("terrain", "cliff", "vegetation", "smooth"):
            return _landscape(op, paint, seed, self.read)
        return _ellipsoid(op, paint, seed)

    def _charge(self, n):
        self.work += n
        require(self.work <= 2_500_000, "Recipe work budget exceeded. Split into stages.")

    def compile(self):
        for i, op in enumerate(self.args["operations"]):
            self.guard()
            try:
                explicit = {}
                for n, (p, state) in enumerate(self._generate(op, op.get("seed", self.seed))):
                    if n % 4096 == 0:
                        self.guard()
                    require(inside(self.bounds, p), f"{p} outside authorized build area")
                    explicit[p] = state
                    require(len(explicit) <= self.limit, "Shape exceeds limit")
                for s in _unique(explicit.values()):
                    _material(s)
                repeat = op.get("repeat", {"count": 1, "offset": [0, 0, 0]})
                symmetry = op.get("symmetry", "none")
                for axis in ("x", "z"):
                    if symmetry in (axis, "both"):
                        k = AXES.index(axis)
                        lookup = self.transformed(explicit.values(), 0, axis)
                        for p, s in list(explicit.items()):
                            reflected = list(p)
                            reflected[k] = self.bounds["min"][k]+self.bounds["max"][k]-p[k]
                            explicit.setdefault(tuple(reflected), lookup[s])
                self._charge(len(explicit) * repeat["count"])
                for n in range(repeat["count"]):
                    for p, s in explicit.items():
                        q = offset(p, repeat["offset"], n)
                        require(inside(self.bounds, q), f"Repeat exceeds authorization at {q}")
                        self.edits[q] = s
                        require(len(self.edits) <= self.limit, "Build exceeds configured limit")
            except (KeyError, TypeError, ValueError) as exc:
                raise ValueError(f"Operation {i+1} ({op.get('shape')}): {exc}") from exc
        self.transformed(self.edits.values())
        changed, conflicts = {}, []
        overwrite = self.args.get("overwrite", False)
        for p, state in self.edits.items():
            actual = self.existing(p)
            if _state_matches(state, actual):
                continue
            if not overwrite and not _air(actual) and len(conflicts) < 12:
                conflicts.append({"pos": list(p), "existing": actual, "proposed": state})
            changed[p] = state
        histogram = Counter(s.split("[", 1)[0].removeprefix("minecraft:") for s in changed.values())
        return changed, {"planned": len(self.edits), "edits": len(changed), "unchanged": len(self.edits)-len(changed),
                         "materials": dict(histogram.most_common(32)), "materialTypes": len(histogram),
                         "conflicts": conflicts, "tilesRead": self.scan_count}
