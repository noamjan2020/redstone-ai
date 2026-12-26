"""Read-only visual instruments. All block states and power levels come from one server scan."""
from __future__ import annotations

import json
import math
import re
import stat
import uuid
from collections import Counter
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from . import camera

# Axis, sign pairs for screen right, screen down and nearest depth, followed by camera yaw/pitch.
VIEWS = {
    "top":    ((0, 1), (2, 1), (1, 1), 180, 90),
    "bottom": ((0, 1), (2,-1), (1,-1), 180,-90),
    "front":  ((0, 1), (1,-1), (2, 1), 180, 0),
    "back":   ((0,-1), (1,-1), (2,-1), 0, 0),
    "left":   ((2, 1), (1,-1), (0,-1), -90, 0),
    "right":  ((2,-1), (1,-1), (0, 1), 90, 0),
}
POINT = {"type":"array","items":{"type":"integer"},"minItems":3,"maxItems":3}
BOX = {"min": POINT, "max": POINT}
IDENT = {"type":"string","pattern":"^[A-Za-z0-9_-]{1,40}$"}
FLAG = {"type":"boolean"}
TOOLS = [
    {"name":"camera", "description":"Capture an actual lab framebuffer PNG. Choose dashboard:true, "
        "an explicit x,y,z,yaw,pitch pose in degrees, or min,max,view with optional distance from box center. "
        "No player movement. Positive pitch looks down. Close any menu first.",
     "inputSchema":{"type":"object","additionalProperties":False,"properties":{
         **BOX,"dashboard":FLAG,"view":{"type":"string","enum":list(VIEWS)},
         "distance":{"type":"number","minimum":0.1,"maximum":96},
         **{key:{"type":"number","minimum":low,"maximum":high} for key,low,high in
            (("x",-80,80),("z",-80,80),("y",-5,135),("yaw",-360,360),("pitch",-90,90))}
     }}},
    {"name":"diagram", "description":"Render a scan as an orthographic layer, transparent cutaway or exploded "
        "isometric view. Numbers/colors show own signal. Optional layer is an absolute Y (top/bottom), Z "
        "(front/back) or X (left/right). Highlight positions, save a named baseline or compare it with the same bounds.",
     "inputSchema":{"type":"object","additionalProperties":False,"required":["min","max"],"properties":{
         **BOX,"view":{"type":"string","enum":[*VIEWS,"exploded"]},"layer":{"type":"integer"},
         "depth":{"type":"integer","minimum":1,"maximum":96,"description":"Layer count away from the eye, starting at layer."},
         "transparent":FLAG,"signals":FLAG,"highlight":{"type":"array","items":POINT,"maxItems":12},
         "save_as":IDENT, "compare_to":IDENT,
     }}}
] + camera.TOOLS


def _point(value):
    if not isinstance(value, (list, tuple)) or len(value) != 3 or any(type(c) is not int for c in value):
        raise ValueError("Expected three integer coordinates")
    return tuple(value)


def _bounds(args):
    lo, hi = _point(args.get("min")), _point(args.get("max"))
    if not all(a <= u <= v <= b for a,u,v,b in zip((-48,16,-48),lo,hi,(47,79,47))):
        raise ValueError("Expected ordered, inclusive lab bounds")
    if math.prod(v-u+1 for u,v in zip(lo,hi)) > 32768:
        raise ValueError("Use a region of at most 32,768 cells")
    return lo, hi


def _camera(args):
    keys = ("x","y","z","yaw","pitch")
    if args.get("dashboard") is True:
        if set(args) != {"dashboard"}:
            raise ValueError("Dashboard and camera pose are separate captures")
        return {"dashboard":True}
    if any(k in args for k in keys):
        if any(key not in args for key in keys) or set(args) & {"view","min","max","distance"}:
            raise ValueError("Give all five pose fields or min, max and view")
        pose = {key:args[key] for key in keys}
    else:
        lo, hi = _bounds(args)
        view = args.get("view","top")
        if view not in VIEWS:
            raise ValueError("Unknown camera view")
        (u,_),(v,_),(d,side),yaw,pitch = VIEWS[view]
        size = [b-a+1 for a,b in zip(lo,hi)]
        distance = args.get("distance", size[d]/2 + max(size[u],size[v]) * 0.92 + 1)
        if type(distance) not in (int,float) or not 0.1 <= distance <= 96:
            raise ValueError("Distance must be in 0.1..96")
        pos = [(a+b+1)/2 for a,b in zip(lo,hi)]
        pos[d] += side * distance
        pose = dict(zip(keys,(*pos,yaw,pitch)))
    for key,(low,high) in zip(keys,[(-80,80),(-5,135),(-80,80),(-360,360),(-90,90)]):
        if type(pose[key]) not in (int,float) or not low <= pose[key] <= high:
            raise ValueError(f"Camera {key} must be in {low}..{high}. Reduce distance or specify a pose.")
    return pose


def _decode(scan, lo, hi):
    if _bounds(scan) != (lo,hi):
        raise ValueError("Visual comparison requires identical regions")
    sx,sy,sz = [b-a+1 for a,b in zip(lo,hi)]
    count = sx * sy * sz
    palette = scan["palette"]
    if not isinstance(palette,list) or any(not isinstance(s,str) or len(s)>1024 for s in palette):
        raise ValueError("Invalid palette")
    if "signals" not in scan:
        raise RuntimeError("This lab needs a scan implementation with measured signals")
    signals = {}
    for index,power in scan["signals"]:
        if not 0 <= index < count or not 0 < power <= 15:
            raise ValueError("Invalid measured signal")
        signals[index] = power
    out = {}
    i = 0
    for length,key in scan["runs"]:
        if not 0 < length <= count-i or not 0 <= key < len(palette):
            raise ValueError("Invalid scan run")
        state = palette[key].removeprefix("minecraft:")
        if state not in ("air","void_air","cave_air"):
            for j in range(i, i+length):
                p = lo[0]+j%sx, lo[1]+j//(sx*sz), lo[2]+(j//sx)%sz
                out[p] = (state, signals.get(j,0))
        i += length
    if i != count:
        raise ValueError("Truncated region")
    return out


def _baseline(root, name):
    if not isinstance(name,str) or not re.fullmatch(IDENT["pattern"],name):
        raise ValueError("Use 1-40 letters, digits, underscores or dashes for baseline names")
    folder = root / "visuals"
    folder.mkdir(exist_ok=True,parents=True)
    p = folder / f"scan-{name}.json"
    if folder.resolve() != root.resolve() / "visuals" or p.is_symlink():
        raise ValueError("Unsafe baseline path")
    return p


@lru_cache(maxsize=16)
def _font(size, bold=False):
    try:
        return ImageFont.truetype("consolab.ttf" if bold else "consola.ttf",size)
    except OSError:
        return ImageFont.load_default(size=size)


BG,GRID,TEXT,MUTED = "#10151B","#263341","#EAF2F8","#A6BAC8"
CHANGE = {"added":"#64E39B","removed":"#FF7373","changed":"#FFD178"}
HILITE = "#65D8FF"
ICONS = {
    "redstone_wire":"W","repeater":"R","comparator":"C","lever":"L","redstone_lamp":"La",
    "redstone_torch":"T","redstone_wall_torch":"T","observer":"O","piston":"P",
    "sticky_piston":"SP","piston_head":"H","moving_piston":"M","redstone_block":"B",
    "target":"Ta","dropper":"Dr","dispenser":"Di","hopper":"Ho","chest":"Ch","barrel":"Ba",
}
# Recognizable material families. These colors describe the block, never a calculated signal.
MATERIAL = {"slime_block":"#569960","honey_block":"#b27633","glass":"#5f8793",
            "obsidian":"#473C68","stone":"#596777","stone_bricks":"#687481"}


def _power(level):
    return (108+9*level, 48+level*8, 57+level*2)


def _glyph(kind):
    if kind.endswith("_button"): return "Bt"
    if kind.endswith("_pressure_plate"): return "Pl"
    return ICONS.get(kind,"")


def _wire(draw,state,x,y,s,view,fill):
    for name,delta in (("east",(1,0,0)),("west",(-1,0,0)),("north",(0,0,-1)),("south",(0,0,1))):
        if not re.search(rf"\b{name}=(side|up)\b",state):
            continue
        (u,su),(v,sv),*_ = VIEWS[view]
        draw.line((x,y,x+delta[u]*su*s//2,y+delta[v]*sv*s//2), fill=fill,width=max(2,s//5))
    r = s//4
    draw.rectangle((x-r,y-r,x+r,y+r),fill=fill)


def _draw(args, lo, hi, scan, data, old):
    view = args.get("view","top")
    exploded = view == "exploded"
    if not exploded and view not in VIEWS:
        raise ValueError("Unknown view")
    (u,su),(v,sv),(axis,sign),*_ = VIEWS["top" if exploded else view]
    layer = args.get("layer")
    depth = args.get("depth",1)
    if layer is None and "depth" in args:
        raise ValueError("Specify layer with depth")
    if type(depth) is not int or not 1 <= depth <= 96:
        raise ValueError("Depth must be in 1..96")
    if layer is not None and (type(layer) is not int or not lo[axis] <= layer <= hi[axis]):
        raise ValueError(f"Layer outside {lo[axis]}..{hi[axis]}")
    def visible(p):
        return layer is None or 0 <= (layer-p[axis])*sign < depth
    marks = [_point(p) for p in args.get("highlight",[])]
    if len(marks)>12 or any(not visible(p) or not all(a<=k<=b for a,k,b in zip(lo,p,hi)) for p in marks):
        raise ValueError("Choose at most twelve coordinates within the visible slice")
    points = set(data) | set(marks)
    if old is not None: points.update(old)
    delta = {}
    for p in points:
        if old is not None and data.get(p)!=old.get(p):
            delta[p] = "added" if p not in old else "removed" if p not in data else "changed"
    cells = [p for p in points if visible(p)]
    dims = [b-a+1 for a,b in zip(lo,hi)]
    width,height = dims[u],dims[v]
    def start(a,s): return lo[a] if s>0 else hi[a]
    if exploded:
        ymin = min((p[1] for p in cells),default=lo[1])
        ymax = max((p[1] for p in cells),default=hi[1])
        # Each Y level is pulled apart along the up axis, while preserving the X/Z grid.
        width = (dims[0]+dims[2])/2
        height = (dims[0]+dims[2])/4 + (ymax-ymin)*1.5 + 0.6
    s = min(74,max(8,int(min(1450/width,1180/height))))
    xsize,ysize = max(760,math.ceil(width*s)+112),math.ceil(height*s)+194+24*len(marks)
    if old is not None: ysize += 26
    im = Image.new("RGB",(xsize,ysize),BG)
    draw = ImageDraw.Draw(im,"RGBA")
    def text(x,y,title,color=TEXT,size=16,anchor="lm",bold=False):
        draw.text((x,y), title, font=_font(size,bold),fill=color,anchor=anchor)
    def line(x1,y1,x2,y2,color=GRID):
        draw.line((x1,y1,x2,y2),fill=color)
    left,top = (xsize-round(width*s))//2,110
    text(24,27,view.title() + (" view" if not exploded else " layers"),size=23,bold=True)
    text(xsize-24,27,f"Tick {scan['tick']}    {len(data):,} blocks",MUTED,16,"rm")
    caption = f"{lo} to {hi}"
    if layer is not None:
        caption += f"    {'XYZ'[axis]} = {layer}    Depth {depth}"
    elif exploded:
        caption += "    X down-right    Z down-left    Y up"
    text(24,58,caption,MUTED)
    line(24,78,xsize-24,78)
    if not exploded:
        for i in range(int(width)+1):
            x = left+i*s
            line(x,top,x,top+height*s)
            if i<width and i%max(1,math.ceil(40/s))==0:
                text(x+s//2,top-15,"XYZ"[u]+str(start(u,su)+i*su),MUTED,13,"mm")
        for i in range(int(height)+1):
            y = top+i*s
            line(left,y,left+width*s,y)
            if i<height and i%max(1,math.ceil(20/s))==0:
                text(left-9,y+s//2,"XYZ"[v]+str(start(v,sv)+i*sv),MUTED,13,"rm")
        cells.sort(key=lambda p:(sign*p[axis],p))
    else:
        cells.sort(key=lambda p:(p[1],p[0]+p[2],p[0]))
    def center(p):
        if exploded:
            dx,dy,dz = [i-j for i,j in zip(p,lo)]
            return (round(left+(dx-dz+dims[2])*s/2), round(top+((dx+dz+1)/4+1.5*(ymax-p[1]))*s))
        return (left+(p[u]-start(u,su))*su*s+s//2, top+(p[v]-start(v,sv))*sv*s+s//2)
    show_power = args.get("signals",True)
    labels = []
    def paint(p):
        x,y = center(p)
        state,powr = data.get(p,(old or {}).get(p,("air",0)))
        if state=="air": return
        kind = state.split("[")[0]
        glyph = _glyph(kind)
        color = _power(powr) if show_power and (powr or kind=="redstone_wire") else (
            "#9F8044" if kind=="redstone_lamp" and "lit=true" in state
            else "#426675" if glyph else MATERIAL.get(kind,"#4A5868"))
        border = CHANGE.get(delta.get(p),"#111A24")
        alpha = 130 if p in delta and delta[p]=="removed" else 65 if args.get("transparent") and not glyph else 255
        if isinstance(color,str): color = tuple(bytes.fromhex(color[1:]))
        rgba = (*color,alpha)
        r = s//2-1
        outline = max(1,s//16) if p in delta else 1
        if exploded:
            q = max(1,r//2)
            diamond = [(x-r,y),(x,y-q),(x+r,y),(x,y+q)]
            h = max(2,int(s*(0.18 if glyph else 0.45)))
            for side,dark in ((0,0.7),(2,0.53)):
                tip = diamond[side]
                draw.polygon([tip,(x,y+q),(x,y+q+h),(tip[0],y+h)],fill=(*[int(v*dark) for v in color],alpha),outline=border)
            draw.polygon(diamond,fill=rgba,outline=border,width=outline)
        elif kind=="redstone_wire" and view in ("top","bottom"):
            _wire(draw,state,x,y,s,view,rgba)
            if p in delta: draw.rectangle((x-r,y-r,x+r,y+r),outline=border,width=outline)
        else:
            draw.rectangle((x-r,y-r,x+r,y+r),fill=rgba,outline=border,width=outline)
        if p in delta and delta[p]=="removed":
            draw.line((x-r,y-r//2,x+r,y+r//2),fill=border,width=max(1,s//13))
            draw.line((x-r,y+r//2,x+r,y-r//2),fill=border,width=max(1,s//13))
        if s>=20 and (glyph or powr):
            tag = str(powr) if show_power and kind=="redstone_wire" else glyph
            if show_power and powr and kind!="redstone_wire":
                tag = f"{glyph} {powr}" if s>=42 else str(powr)
            if tag:
                size = min(17,max(10,s//4 if exploded else s//3))
                labels.append((p,x,y,tag,size))
    for p in cells: paint(p)
    # Only annotate the closest visible component in an orthographic column.
    used=set()
    if not exploded and not args.get("transparent"):
        nearest = {center(p):p for p in cells if p in data or p in delta}
    else:
        nearest = {}
    for p,x,y,tag,size in reversed(labels):
        if (x,y) in used or nearest.get((x,y),p) != p: continue
        used.add((x,y))
        draw.text((x,y),tag,font=_font(size,True),fill="white",anchor="mm",stroke_fill=BG,stroke_width=1)
    info = []
    for n,p in enumerate(marks,1):
        x,y = center(p)
        r = max(5,s//2-1)
        if exploded:
            draw.polygon([(x-r,y),(x,y-r//2),(x+r,y),(x,y+r//2)],outline=HILITE,width=2)
            tx,ty = x-10,y-r//2-17
        else:
            draw.rectangle((x-r,y-r,x+r,y+r),outline=HILITE,width=2)
            tx,ty=x-r,y-r
        draw.rectangle((tx,ty,tx+19,ty+15),fill=HILITE)
        text(tx+10,ty+8,str(n),BG,12,"mm",True)
        state,powr=data.get(p,("air",0))
        info.append({"pos":list(p),"state":state,"power":powr})
    row = math.ceil(top+height*s)+24
    line(24,row-6,xsize-24,row-6)
    if show_power:
        text(24,row+16,"Own signal",MUTED)
        for i in range(16):
            x = 136 + i*23
            draw.rectangle((x,row+4,x+21,row+26),fill=_power(i))
            text(x+10,row+15,str(i),TEXT if i<8 else BG,13,"mm",True)
    text(xsize-24,row+16,"R repeater   C comparator",MUTED,14,"rm")
    if old is not None:
        row += 26
        counts=Counter(delta.values())
        for n,(key,color) in enumerate(CHANGE.items()):
            text(24+n*190,row+16,f"{counts[key]} {key}",color,16)
    for n,detail in enumerate(info,1):
        row += 24
        text(24,row+16,f"{n:2}   {tuple(detail['pos'])}    {detail['state'].split('[')[0]}    Power {detail['power']}",HILITE)
    summary = {"source":"Minecraft block scan","tick":scan["tick"],"view":view,
               "blocks":len(data),"highlights":info,"width":xsize,"height":ysize}
    if old is not None:
        summary["region_changes"] = dict(Counter(delta.values()))
        summary["slice_changes"] = dict(Counter(delta[p] for p in cells if p in delta))
    return im,summary


def _retain(root, summary):
    """Bound only bridge-generated previews. Never follow links or touch named visual baselines."""
    folder = Path(root) / "images"
    if not folder.exists(): return summary
    if folder.resolve() != Path(root).resolve() / "images":
        raise ValueError("Unsafe image directory")
    active = {Path(p).resolve() for p in summary.get("images",[])}
    if "image" in summary: active.add(Path(summary["image"]).resolve())
    owned = re.compile(r"(?:(?:camera|diagram)-[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}|diagram-[0-9a-f]{32})\.png")
    images = []
    for path in folder.iterdir():
        if not owned.fullmatch(path.name): continue
        info = path.lstat()
        if (stat.S_ISREG(info.st_mode) and info.st_nlink==1 and
                not (getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)
                and path.resolve() == folder.resolve() / path.name):
            images.append((path.resolve(),info))
    used = 0
    for i,(path,info) in enumerate(sorted(images,key=lambda item:(item[0] in active,item[1].st_mtime_ns),reverse=True)):
        if path not in active and (i >= 96 or used + info.st_size > 192 * 1024 * 1024):
            try:
                if path.resolve() == path and path.lstat().st_ino == info.st_ino:
                    path.unlink()
            except OSError:
                summary["retention_warning"] = "A cached preview is locked"
        else:
            used += info.st_size
    return summary


def execute(name, args, call, root):
    """The MCP host attaches data/images/*.png. Baselines are separate from world checkpoints."""
    if name in camera.NAMES:
        result = camera.execute(name,args,call,root)
        return _retain(root,result) if "image" in result or "images" in result else result
    if name == "camera":
        pose = _camera(args)
        result = call("capture",pose)
        result["pose"] = pose
        return _retain(root,result)
    if name != "diagram":
        raise ValueError("Unknown visual tool")
    lo,hi = _bounds(args)
    root = Path(root)
    baseline = _baseline(root,args["save_as"]) if "save_as" in args else None
    if baseline and (baseline.exists() or len(list(baseline.parent.glob("scan-*.json")))>=64):
        raise ValueError("Use a fresh visual baseline name. Limit is 64 saved scans.")
    old = None
    if "compare_to" in args:
        path = _baseline(root,args["compare_to"])
        if not path.is_file() or path.stat().st_size > 8_388_608:
            raise ValueError("Missing or oversized baseline")
        old = _decode(json.loads(path.read_bytes()),lo,hi)
    scan = call("scan",{"min":list(lo),"max":list(hi),"signals":True})
    data = _decode(scan,lo,hi)
    image, summary = _draw(args,lo,hi,scan,data,old)
    folder = root / "images"
    folder.mkdir(parents=True,exist_ok=True)
    if folder.resolve() != root.resolve() / "images":
        raise ValueError("Unsafe image directory")
    out = folder / f"diagram-{uuid.uuid4()}.png"
    with image: image.save(out)
    summary["image"] = str(out.resolve())
    if baseline:
        payload = json.dumps(scan,separators=(",",":")).encode()
        if len(payload)>8_388_608: raise ValueError("Baseline too large")
        with baseline.open("xb") as f: f.write(payload)
        summary["saved"] = args["save_as"]
    return _retain(root,summary)
