"""Photographic inspection of the lab. Every source frame comes from the Minecraft renderer."""
from __future__ import annotations

import itertools
import json
import math
import re
import shutil
import uuid
from pathlib import Path

from PIL import Image


def _num(low, high, kind="number"):
    return {"type":kind, "minimum":low, "maximum":high}


def _array(item, low=3, high=3):
    return {"type":"array", "items":item, "minItems":low, "maxItems":high}


def _enum(*choices):
    return {"type":"string", "enum":list(choices)}


def _object(props, required=()):
    return {"type":"object", "properties":props, "required":list(required), "additionalProperties":False}


def _tool(name, description, props, *required):
    return {"name":name, "description":description, "inputSchema":_object(props,required)}


VIEWS = {
    "front":(0,0), "back":(180,0), "left":(-90,0), "right":(90,0),
    "top":(0,90), "bottom":(0,-90), "birdseye":(34,60),
    "front_left":(-34,18), "front_right":(34,18), "rear_left":(-146,18), "rear_right":(146,18)
}
FLAG = {"type":"boolean"}
POINT = _array(_num(-80,135))
BLOCK = _array(_num(-48,79,"integer"))
BOX = {"min":BLOCK,"max":BLOCK}
POSITION = {"position":POINT,"x":_num(-80,80),"y":_num(-5,135),"z":_num(-80,80)}
ROTATE = {"yaw":_num(-360,360),"pitch":_num(-90,90)}
LOOK = {"target":POINT,"block":BLOCK}
LENS = {"fov":_num(20,110), "time":_enum("world","day","sunset","night"),
        "hide_player":FLAG, "settle_ms":_num(350,4000,"integer")}
ORBIT = {"angle":_num(-360,360), "elevation":_num(-90,90), "distance":_num(0.1,180),
         "margin":_num(1,2)}
SHOT = {**POSITION,**ROTATE,**LOOK,**BOX,**LENS,**ORBIT,"view":_enum(*VIEWS)}
LABEL = {"type":"string","pattern":"^[A-Za-z0-9_-]{1,40}$"}
TOOLS = [
    _tool("capture_view","Return a Minecraft PNG. Supply position [x,y,z] and target (continuous XYZ), block "
          "(integer center), or yaw and pitch. Supply only min/max to frame a structure. Optional view, fov "
          "(vertical degrees), time (day, sunset, night, world). Empty takes the current camera.",SHOT),
    _tool("capture_orbit","Return evenly spaced real views around an inclusive box. Angle 0 is south, "
          "90 east. Default four exposures at 20 degrees elevation.",{**BOX,**LENS,**ORBIT,
          "count":_num(2,8,"integer"),"sweep":_num(1,360)},"min","max"),
    _tool("capture_architectural_views","Automatically frame the chosen architectural views, including "
          "obliques and birdseye. Default four exterior corners and one elevated shot.",
          {**BOX,**LENS,"margin":ORBIT["margin"],"views":_array(_enum(*VIEWS),1,8)},"min","max"),
    _tool("capture_closeup","Frame a specific block center with a detail lens. Optional camera position or "
          "angle, elevation and distance. Check occlusion by moving the viewpoint.",
          {"block":BLOCK,**POSITION,**LENS,**ORBIT,"view":_enum(*VIEWS)},"block"),
    _tool("inspect_interior","Capture a sequence of first-person room views. Set eye position or room min/max "
          "(min Y is the walkable floor surface). Default four horizontal directions.",
          {**BOX,**POSITION,**ROTATE,**LENS,"eye_height":_num(0.1,3),
           "count":_num(1,8,"integer")}),
    _tool("capture_walkthrough","Capture ordered first-person camera stops. Each specifies position and optional "
          "target, block, or yaw/pitch. Missing rotations face the next point. Set eye_height=1.62 for foot coordinates.",
          {**LENS,"points":_array(_object({"position":POINT,**ROTATE,**LOOK,**LENS},["position"]),2,8),
           "eye_height":_num(0,3)},"points"),
    _tool("capture_panorama","Capture four overlapping Minecraft views and reproject them into a 360-degree "
          "cylindrical panorama. Include individual frames with faces=true. Keep the world frozen for best seams.",
          {**POSITION,"yaw":ROTATE["yaw"],"time":LENS["time"],"hide_player":FLAG,
           "settle_ms":LENS["settle_ms"],"faces":FLAG}),
    _tool("capture_before_after","phase before saves a uniquely named real screenshot using capture_view "
          "arguments. phase after reuses its exact camera settings and returns both images for visual comparison.",
          {**SHOT,"phase":_enum("before","after"),"name":LABEL},"phase","name"),
    _tool("set_camera_position","Move the live inspection camera without teleporting the player. Supply "
          "position or individual x, y, z. Release with release_camera.",POSITION),
    _tool("set_camera_rotation","Set live view direction, in Minecraft degrees. Positive pitch looks down.",
          ROTATE,"yaw","pitch"),
    _tool("set_camera_fov","Set the live vertical field of view without editing game options.",
          {"fov":LENS["fov"]},"fov"),
    _tool("focus_camera","Aim a live camera at a block, continuous target or structure bounds. For a single "
          "target, omit position and framing controls to aim from the current eye.",SHOT),
    _tool("cinematic_camera","Start a smooth live orbit while the builder works. Supply min/max and optional "
          "speed in degrees per real second. Use enabled=false or release_camera to stop.",
          {**BOX,**LENS,**ORBIT,"enabled":FLAG,"speed":_num(-45,45)}),
    _tool("release_camera","Release live camera, FOV, HUD and lighting overrides. Opening the dashboard also releases them.",{}),
]
NAMES = {entry["name"] for entry in TOOLS}


def _triple(point, name="position", block=False):
    if not isinstance(point,(tuple,list)) or len(point)!=3:
        raise ValueError(f"{name} requires three coordinates")
    for k,a,b in zip(point,(-48,16,-48) if block else (-80,-5,-80),(47,79,47) if block else (80,135,80)):
        if type(k) not in ((int,) if block else (float,int)) or not a<=k<=b:
            raise ValueError(f"{name} out of range at {k}. Reframe the shot or shorten the distance.")
    return tuple(point)


def _box(args):
    lo,hi=(_triple(args.get(k),k,True) for k in ("min","max"))
    if any(a>b for a,b in zip(lo,hi)):
        raise ValueError("Use ordered inclusive min and max")
    return lo,hi


def _center(box):
    return tuple((a+b+1)/2 for a,b in zip(*box))


def _position(args):
    if "position" in args:
        if set(args) & {"x","y","z"}: raise ValueError("Choose position or x,y,z")
        return _triple(args["position"])
    if set(args) & {"x","y","z"}:
        return _triple([args.get(k) for k in "xyz"])
    return None


def _dot(a,b):
    return sum(i*j for i,j in zip(a,b))


def _aim(eye,target):
    dx,dy,dz = (b-a for a,b in zip(eye,target))
    horizontal = math.hypot(dx,dz)
    if horizontal < 1e-9 and abs(dy)<1e-9: raise ValueError("Eye coincides with target")
    yaw = math.degrees(math.atan2(-dx,dz)) if horizontal > 1e-9 else 180
    return yaw, -math.degrees(math.atan2(dy,horizontal))


def _basis(angle,elevation):
    a,e=map(math.radians,(angle,elevation))
    sa,ca,se,ce=math.sin(a),math.cos(a),math.sin(e),math.cos(e)
    return (sa*ce,se,ca*ce), (ca,0,-sa), (-sa*se,ce,-ca*se)


def _fit(box,angle,elevation,fov,aspect,margin):
    """Fit all eight corners against the horizontal and vertical perspective frustum planes."""
    eye,right,up = _basis(angle,elevation)
    v = math.tan(math.radians(fov)/2)
    h = v * aspect
    half = [(b-a+1)/2 for a,b in zip(*box)]
    return 0.12 + max(_dot(p,eye)+margin*max(abs(_dot(p,right))/h,abs(_dot(p,up))/v)
                      for p in itertools.product(*[(-r,r) for r in half]))


def _preset(args):
    view = args.get("view")
    if view:
        if "angle" in args or "elevation" in args:
            raise ValueError("Use a view preset or explicit angle and elevation")
        return VIEWS[view]
    return args.get("angle",32),args.get("elevation",18)


def _state(call):
    state = call("capture", {"action":"state"})
    if min(state["width"],state["height"])<1:
        raise RuntimeError("Restore the Minecraft window to inspect it")
    # A running player's FOV multiplier and unbounded turns can exceed the free-camera limits.
    state["fov"]=max(20,min(110,state["fov"]))
    if "yaw" in state: state["yaw"]=math.remainder(state["yaw"],360)
    return state


def _frame(args,state):
    eye = _position(args)
    box = _box(args) if {"min","max"} & set(args) else None
    if sum([box is not None,"target" in args,"block" in args]) > 1:
        raise ValueError("Choose one target, block or bounding box")
    if "block" in args:
        block = _triple(args["block"],"block",True)
        box = block,block
    target = _center(box) if box else _triple(args["target"],"target") if "target" in args else None
    fov = args.get("fov",state["fov"] if state.get("active") else 62)
    if not 20<=fov<=110: raise ValueError("Use a vertical field of view from 20 to 110 degrees")
    if target and set(args) & ROTATE.keys():
        raise ValueError("Choose target or yaw/pitch")
    if (eye or not target) and set(args) & (ORBIT.keys() | {"view"}):
        raise ValueError("Framing controls need a target without an explicit position")
    if not eye and target:
        angle,elev = _preset(args)
        dist = args.get("distance")
        if dist is None:
            dist = _fit(box,angle,elev,fov,state["width"]/state["height"],args.get("margin",1.15)) if box else 5
        if not 0.1<=dist<=180: raise ValueError("Distance out of range")
        eye = _triple([round(c+d*dist,6) for c,d in zip(target,_basis(angle,elev)[0])])
    if not eye: eye = _position({k:state[k] for k in "xyz"})
    if target:
        yaw,pitch = _aim(eye,target)
    else:
        yaw,pitch = args.get("yaw",state["yaw"]),args.get("pitch",state["pitch"])
    pose = dict(zip("xyz",eye))
    pose.update(yaw=math.remainder(yaw,360),pitch=pitch,fov=fov,time=args.get("time",state["time"]),
                hide_player=args.get("hide_player",state["hide_player"]), settleMs=args.get("settle_ms",700))
    if box:
        pose.update(minX=box[0][0],minZ=box[0][2],maxX=box[1][0],maxZ=box[1][2])
    elif target:
        pose.update(minX=math.floor(target[0]),minZ=math.floor(target[2]),
                    maxX=math.floor(target[0]),maxZ=math.floor(target[2]))
    return pose


def _expose(call, pose, label):
    result = call("capture",dict(pose,action="capture"))
    return {**result,"pose":pose,"label":label}


def _collection(frames):
    return {"images":[str(f["image"]) for f in frames],"frames":frames}


def _series(name,args,state):
    lens = {k:v for k,v in args.items() if k in LENS}
    if name=="capture_orbit":
        count = args.get("count",4)
        sweep = args.get("sweep",360)
        step = sweep / (count if sweep==360 else count-1)
        for i in range(count):
            angle = args.get("angle",0)+i*step
            yield f"orbit {angle%360:g} deg",_frame(dict(args,angle=angle,elevation=args.get("elevation",20)),state)
    elif name=="capture_architectural_views":
        for view in dict.fromkeys(args.get("views",["front_left","front_right","rear_right","rear_left","birdseye"])):
            yield view,_frame(dict(args,view=view),state)
    elif name=="inspect_interior":
        eye = _position(args)
        if eye and ("min" in args or "max" in args):
            raise ValueError("Choose eye position or room bounds")
        if not eye:
            box = _box(args)
            x,_,z = _center(box)
            eye = (x,box[0][1]+args.get("eye_height",1.62),z)
        count = args.get("count",4)
        lens.setdefault("fov",76)
        for i in range(count):
            yield f"room {i+1}",_frame(dict(lens,position=eye,yaw=args.get("yaw",180)+i*360/count,
                                             pitch=args.get("pitch",0)),state)
    elif name=="capture_walkthrough":
        points = [lens | row for row in args["points"]]
        for row in points:
            x,y,z = _triple(row["position"])
            row["position"] = [x,y+args.get("eye_height",0),z]
        previous = None
        for i,row in enumerate(points):
            if not (row.keys() & (ROTATE.keys() | LOOK.keys())):
                if i+1<len(points):
                    row["target"] = points[i+1]["position"]
                else:
                    row.update(yaw=previous["yaw"],pitch=previous["pitch"])
            previous = _frame(row,state)
            yield f"walk {i+1}",previous
    else:
        raise ValueError("Unknown capture series")


def _image_folder(root):
    folder=Path(root)/"images"
    folder.mkdir(parents=True,exist_ok=True)
    if folder.resolve()!=Path(root).resolve()/"images":
        raise ValueError("Unsafe preview directory")
    return folder.resolve()


def _raw(path,folder):
    path=Path(path)
    if path.resolve().parent!=folder or path.is_symlink() or path.suffix.lower()!=".png" or not path.is_file():
        raise ValueError("Expected a local Minecraft PNG")
    return path


def _panorama(call,root,args,state):
    """Four yaw samples. Reproject image columns to constant angular increments."""
    width,height=state["width"],state["height"]
    aspect=width/height
    fov=math.degrees(2*math.atan(math.tan(math.radians(46))/aspect))
    if not 20<=fov<=110:
        raise ValueError("Use a 4:3 or 16:9 Minecraft window for a panoramic capture")
    poses=[_frame(dict(args,yaw=args.get("yaw",0)+90*i,pitch=0,fov=fov),state) for i in range(4)]
    frames=[_expose(call,p,f"panorama {i+1}") for i,p in enumerate(poses)]
    if any((f["width"],f["height"])!=(width,height) for f in frames):
        raise RuntimeError("Window size changed during panorama")
    folder=_image_folder(root)
    focal=height/(2*math.tan(math.radians(fov/2)))
    side=min(1024,max(1,int(focal*math.pi/2)))
    # Crop all faces to the largest common cylindrical vertical span at each seam.
    half=max(1,int(height*math.sqrt(0.5)*0.49))
    out_height=max(2,round(half*2*side/(focal*math.pi/2)))
    mesh=[]
    def edge(x):
        angle=(x/side-0.5)*(math.pi/2)
        u=width/2+focal*math.tan(angle)
        v=half/math.cos(angle)
        return (u,height/2-v),(u,height/2+v)
    for x in range(side):
        tl,bl=edge(x)
        tr,br=edge(x+1)
        mesh.append(((x,0,x+1,out_height),(*tl,*bl,*br,*tr)))
    dest=folder/f"camera-{uuid.uuid4()}.png"
    with Image.new("RGB",(4*side,out_height)) as result:
        for i,frame in enumerate(frames):
            with Image.open(_raw(frame["image"],folder)) as source:
                if source.size!=(width,height): raise RuntimeError("Frame dimensions changed")
                with source.transform((side,out_height),Image.Transform.MESH,mesh,Image.Resampling.BICUBIC) as strip:
                    result.paste(strip,(i*side,0))
        result.save(dest)
    pano={"source":"Cylindrical projection of four Minecraft frames","image":str(dest),
          "width":4*side,"height":out_height,"horizontal_degrees":360,"frames":frames}
    if args.get("faces"):
        pano["images"]=[pano.pop("image")]+[f["image"] for f in frames]
    return pano


def _pair(call,root,args,state):
    label=args["name"]
    if not re.fullmatch(LABEL["pattern"],label): raise ValueError("Invalid comparison name")
    images=_image_folder(root)
    folder=images
    png=folder/f"before-{label}.png"
    meta=png.with_suffix(".json")
    if png.is_symlink() or meta.is_symlink(): raise ValueError("Linked comparisons are not allowed")
    if args["phase"]=="before":
        if png.exists() or meta.exists(): raise ValueError("Choose a fresh comparison name")
        if len(list(folder.glob("before-*.png")))>=32: raise ValueError("Archive old comparisons first. Limit 32.")
        frame=_expose(call,_frame(args,state),"before")
        src=_raw(frame["image"],images)
        if sum(p.stat().st_size for p in folder.glob("before-*.png"))+src.stat().st_size>128*1024*1024:
            raise ValueError("Archive old comparisons first. Limit 128 MiB.")
        frame["image"]=str(png)
        with src.open("rb") as content, png.open("xb") as output:
            shutil.copyfileobj(content,output)
        with meta.open("x",encoding="utf8") as f:
            json.dump({k:v for k,v in frame.items() if k!="image"},f,allow_nan=False)
        return {**frame,"name":label}
    if set(args)!={"phase","name"}:
        raise ValueError("Use only phase and name for the matching after shot")
    if not png.is_file() or not meta.is_file() or meta.stat().st_size>32768:
        raise ValueError("Missing before frame or invalid metadata")
    before=json.loads(meta.read_bytes())
    before["image"]=str(_raw(png,folder))
    pose=before["pose"]
    allowed={"x","y","z","yaw","pitch","fov","time","hide_player","settleMs","minX","minZ","maxX","maxZ"}
    if not isinstance(pose,dict) or set(pose)-allowed: raise ValueError("Invalid saved camera settings")
    after=_expose(call,pose,"after")
    return {**_collection([before,after]),"name":label,
            "same_resolution":(before["width"],before["height"])==(after["width"],after["height"])}


def execute(name,args,call,root):
    if name not in NAMES: raise ValueError("Unknown camera tool")
    if name=="release_camera" or (name=="cinematic_camera" and args.get("enabled") is False):
        return call("capture",{"action":"release"})
    state=_state(call)
    if name=="capture_before_after": return _pair(call,root,args,state)
    if name=="capture_panorama": return _panorama(call,root,args,state)
    if name in {"capture_orbit","capture_architectural_views","inspect_interior","capture_walkthrough"}:
        # Validate the entire camera path before charging the renderer for the first frame.
        planned=list(_series(name,args,state))
        return _collection([_expose(call,pose,label) for label,pose in planned])
    if name=="capture_closeup":
        args={"fov":42,**args}
        if not _position(args):
            args.setdefault("distance",2.6)
    if name in {"capture_view","capture_closeup"}:
        if name=="capture_view" and not set(args) & (BOX.keys()|LOOK.keys()|ORBIT.keys()|{"view"}):
            args={"fov":state["fov"],**args}
        return _expose(call,_frame(args,state),name)
    if name=="set_camera_position" and _position(args) is None:
        raise ValueError("Set position or x, y and z")
    if name=="focus_camera":
        if not set(args) & (BOX.keys()|LOOK.keys()): raise ValueError("Specify a target, block or box")
        if not set(args) & (POSITION.keys()|BOX.keys()|ORBIT.keys()|{"view"}):
            args={**args,"position":[state[k] for k in "xyz"]}
    if name.startswith("set_camera_"):
        args={"fov":state["fov"],**args}
    if name=="cinematic_camera":
        box=_box(args)
        cx,_,cz=_center(box)
        args={"angle":0,"elevation":20,**args}
        if "distance" not in args:
            args["distance"]=max(_fit(box,i,args["elevation"],args.get("fov",state["fov"] if state["active"] else 62),
                                      state["width"]/state["height"],args.get("margin",1.15)) for i in range(0,360,5))
        pose=_frame(args,state)
        pose.update(speed=args.get("speed",5),cx=cx,cz=cz)
    else:
        pose=_frame(args,state)
    return call("capture",dict(pose,action="live"))
