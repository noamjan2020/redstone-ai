"""Architectural planning, visual evidence and reusable details in the existing SQLite store."""
from collections import Counter,deque
from hashlib import sha256
from pathlib import Path
import json, math, re, os
from PIL import Image, ImageOps
from .engine import Memory, _cells, _obj, _tool, _list, _str, _int, _choice, _BOX, _POS, _ID

# Each preset starts a conversation about form and material. A site plan can override all of it.
STYLES={
    "medieval":("Step the gables around a masonry hearth. Cantilever the timber gallery one block.",
                "stone_bricks stripped_spruce_log white_terracotta dark_oak_stairs spruce_trapdoor lantern"),
    "fantasy":("Make one tall lantern spire dominant. Connect two unequal pavilions with a bridge.",
               "calcite warped_planks prismarine_bricks amethyst_block gold_block"),
    "modern":("Offset two horizontal volumes around a double-height courtyard. Screen the glass on its sunny side.",
             "smooth_quartz gray_concrete glass oak_planks azalea_leaves"),
    "futuristic":("Float a lens between stepped ribs. Route lighting along structural joints.",
                  "smooth_quartz cyan_stained_glass iron_block sea_lantern polished_deepslate"),
    "cyberpunk":("Stack irregular shopfronts below a service spine. Cluster color near street level.",
                 "black_concrete gray_concrete cyan_stained_glass magenta_stained_glass ochre_froglight"),
    "japanese":("Set thin walls on a raised veranda. Lift both eaves around a quiet garden.",
                "stripped_dark_oak_log white_concrete red_terracotta deepslate_tile_stairs bamboo_trapdoor"),
    "gothic":("Frame a tall pointed window with buttresses that narrow as they rise.",
              "tuff_bricks polished_tuff stone_brick_wall deepslate_tiles red_stained_glass"),
    "victorian":("Balance an octagonal corner bay with a shaded porch. Carry the sill line around the bay.",
                 "bricks granite quartz_stairs spruce_fence polished_blackstone"),
    "industrial":("Build a sawtooth skylight above three bays and break their rhythm at the loading dock.",
                  "bricks iron_bars copper_block polished_andesite iron_chain"),
    "steampunk":("Group copper pressure vessels around a brick boiler house and expose the maintenance stair.",
                 "bricks cut_copper weathered_copper dark_oak_log iron_bars"),
    "brutalist":("Carve a stepped void from a concrete mass. Reveal the thickness at the entrance.",
                 "light_gray_concrete gray_concrete stone polished_andesite glass"),
    "ancient":("Lead a processional stair to a column court on a layered plinth.",
               "sandstone chiseled_sandstone cut_sandstone smooth_sandstone_stairs gold_block"),
    "organic_fantasy":("Wrap a small room around a forked trunk. Let roots form the ground-floor arches.",
                       "moss_block dark_oak_wood stripped_mangrove_log flowering_azalea_leaves shroomlight")
}
RUBRIC=("silhouette","proportions","depth","palette","detail","interior","landscape","lighting","originality","function","placement")
MODES={"fast":("outline","hero"),
       "quality":("outline","opposite corners","eye level","interior","landscape","revision"),
       "master":("outline","alternate silhouette","orbit","interior walkthrough","close-up","night","revision pair","regression"),
       "live":("outline","cinematic orbit","eye level","completed scene")}
LEAF={"type":"string","pattern":"^[a-zA-Z0-9 _.-]{1,120}\\.(?:png|jpe?g|webp)$"}
NONEMPTY=_str(1200)
NOTES={"type":"object","additionalProperties":NONEMPTY,"maxProperties":24}
THEME={"type":"object","additionalProperties":False,"properties":{k:_int(0,5) for k in RUBRIC}}
PLAN_FIELDS=dict(**_BOX,objective=_str(300),style=_str(90),mode=_choice(*MODES),palette=_list(_str(75),32,1),
                 decisions=NOTES,weights=THEME,references=_list(LEAF,6))
CATEGORY=_choice("building","roof","window","furniture","staircase","landscape","preference","palette","detail","style","failure","correction")
MODELS=_list(LEAF,8)
TOOLS=[
    _tool("site_survey","Inspect live terrain height, material mix, occupancy, facade setbacks and possible isolated blocks. Use inclusive bounds up to 32768 cells.",
          _obj(_BOX,"min","max")),
    _tool("architecture_plan","Record an objective and live site survey before building. Select a style, custom palette, review weights and mode. Add decisions for layout, roof, accessibility, landscape and lighting.",
          _obj(PLAN_FIELDS,"objective","style","min","max")),
    _tool("architecture_check","Measure a plan's current geometry and checklist, compare expected state subsets, probe real lighting and optionally check a conservative walk between feet positions.",
          _obj(dict(plan_id=_ID,start=_POS,end=_POS,probes=_list(_POS,512,1),expected=_list(_obj({"pos":_POS,"state":_str()},"pos","state"),8192,1)),"plan_id")),
    _tool("light_samples","Return block and sky light from the loaded level, without changing time. Use foot or head spaces.",_obj({"positions":_list(_POS,512,1)},"positions")),
    _tool("reference_study","Return local reference images to vision, extract color and edge distribution, suggest materials. Optional comparison to a captured view. Put references in data/references.",
          _obj(dict(files=_list(LEAF,6,1),compare=LEAF),"files")),
    _tool("architecture_review","After looking at the real renders, record strengths, flaws and corrections. Attach image basenames, measurements and optional checkpoint. No inferred aesthetic pass.",
          _obj(dict(plan_id=_ID,stage=_str(120),images=MODELS,observations=NONEMPTY,corrections=NONEMPTY,findings=NOTES,
                    checkpoint=_str(64),preferred={"type":"boolean"},related_test=_ID),"plan_id","stage","images","observations")),
    _tool("catalog_detail","Save a technique, preference, failure, correction or finished build. With bounds, also saves a reusable state blueprint for reuse_design.",
          _obj(dict(**_BOX,plan_id=_ID,category=CATEGORY,title=_str(180),notes=NONEMPTY,images=MODELS),"category","title","notes")),
    _tool("architecture_memory","Search plans, reviews, preferences and reusable details. Give id to retrieve full record with optional original images.",
          _obj(dict(id=_ID,plan_id=_ID,query=_str(100),category=_str(80),limit=_int(1,50),images={"type":"boolean"}))),
]
MATERIALS = {"quartz_block":(235,231,220),"calcite":(210,213,213),"white_terracotta":(210,178,160),
 "sandstone":(222,210,160),"spruce_planks":(110,81,48),"dark_oak_log":(59,43,25),"bricks":(151,94,81),
 "terracotta":(151,93,67),"cut_copper":(180,98,68),"deepslate_tiles":(51,51,55),"stone":(125,125,125),
 "light_gray_concrete":(125,125,115),"stone_bricks":(120,120,120),"polished_blackstone":(52,45,55),
 "moss_block":(89,109,43),"warped_planks":(40,104,100),"oxidized_copper":(82,161,132),"blue_terracotta":(75,63,91),
 "prismarine_bricks":(100,171,159),"cherry_planks":(225,177,171),"gold_block":(249,214,65),"cyan_concrete":(21,119,137)}
AIR={"air","cave_air","void_air"}

def safe(root,folder,name):
    if not re.fullmatch(LEAF["pattern"],name) or name.startswith(("."," ")):
        raise ValueError("Use a plain image filename, including its extension")
    directory=root/folder
    path=directory/name
    if path.resolve()!=root.resolve()/folder/name or not path.is_file() or path.stat().st_size>12_000_000:
        raise ValueError(f"Missing, redirected or oversized image in data/{folder}: {name}")
    return path

def study(path):
    with Image.open(path) as source:
        if source.width*source.height>20_000_000 or source.format not in ("JPEG","PNG","WEBP"):
            raise ValueError("Use PNG, JPEG or WebP under 20 megapixels")
        image=ImageOps.exif_transpose(source).convert("RGB")
        dims=image.size
        image.thumbnail((160,160))
        indexed=image.quantize(colors=6)
        palette=indexed.getpalette()
        swatches=[]
        for count,i in sorted(indexed.getcolors(),reverse=True):
            color=palette[3*i:3*i+3]
            close=min(MATERIALS,key=lambda m:math.dist(color,MATERIALS[m]))
            swatches.append(dict(rgb=color,share=round(count/(image.width*image.height),3),suggestion=close))
        gray=image.convert("L")
        w,h=gray.size
        edges=[0]*9
        horiz=vert=0
        for y in range(1,h):
            for x in range(1,w):
                p=gray.getpixel((x,y))
                a=abs(p-gray.getpixel((x-1,y)))
                b=abs(p-gray.getpixel((x,y-1)))
                vert+=a; horiz+=b
                edges[(y*3//h)*3+x*3//w]+=a+b
        return dict(file=path.name,size=dims,aspect=round(dims[0]/dims[1],3),palette=swatches,
                    luminance=round(sum(i*n for i,n in enumerate(gray.histogram()))/(w*h),1),
                    edgeEnergy3x3=[round(v/max(1,sum(edges)),3) for v in edges],
                    verticalFraction=round(vert/max(1,vert+horiz),3))

def survey(scan):
    kinds={p:s.split("[")[0].removeprefix("minecraft:") for p,s in _cells(scan)}
    occupied={p:k for p,k in kinds.items() if k not in AIR}
    heights={}; sides=[{}, {}, {}, {}]
    for x,y,z in occupied:
        heights[x,z]=max(y,heights.get((x,z),y))
        for key,depth,face in ((x,z,0),(x,-z,1),(z,x,2),(z,-x,3)):
            sides[face][key,y]=max(depth,sides[face].get((key,y),depth))
    isolated=[]
    for (x,y,z),k in occupied.items():
        if not any((x+dx,y+dy,z+dz) in occupied for dx,dy,dz in ((1,0,0),(-1,0,0),(0,1,0),(0,-1,0),(0,0,1),(0,0,-1))):
            isolated.append([x,y,z])
    ext=list(zip(*occupied))
    dims=[max(v)-min(v)+1 for v in ext] or [0,0,0]
    spans=[max(f.values())-min(f.values()) if f else 0 for f in sides]
    nonzero=[min(heights.values()),max(heights.values())] if heights else []
    return dict(tick=scan["tick"],blocks=len(occupied),size=dims,footprint=len(heights),surfaceY=nonzero,
                materialCount=len(set(occupied.values())),dominant=Counter(occupied.values()).most_common(14),
                facadeDepthRange=dict(zip(("south","north","east","west"),spans)),
                exposedHeights=Counter(heights.values()).most_common(10),isolatedCount=len(isolated),isolated=isolated[:18],
                cached=scan.get("cached",False))

def route(scan,start,end):
    data={p:s.split("[")[0].removeprefix("minecraft:") for p,s in _cells(scan)}
    start,end=tuple(start),tuple(end)
    def can(p):
        x,y,z=p
        return data.get(p) in AIR and data.get((x,y+1,z)) in AIR and data.get((x,y-1,z),'air') not in AIR|{'water','lava'}
    queue=deque([(start,0)] if can(start) else [])
    seen={start}
    while queue:
        (x,y,z),n=queue.popleft()
        if (x,y,z)==end: return n
        for dx,dz in ((1,0),(-1,0),(0,1),(0,-1)):
            for dy in (0,1,-1):
                p=x+dx,y+dy,z+dz
                if p not in seen and can(p):
                    seen.add(p)
                    queue.append((p,n+1))
    return None

def execute(name,a,call,root):
    if name=="light_samples": return call(name,a)
    if name=="reference_study":
        paths=[safe(root,"references",n) for n in a["files"]]
        analyses=[study(p) for p in paths]
        result=dict(references=analyses,review=["Compare primary volumes and proportions","Identify material rhythm, style and lighting in each image","Design an original interpretation and compare the same angles"])
        if "compare" in a:
            image=safe(root,"images",a["compare"])
            current=study(image)
            result["render"]=current
            result["measuredDifferences"]=[dict(luminance=round(current["luminance"]-r["luminance"],1),
                edgeDistributionL1=round(sum(abs(x-y) for x,y in zip(current["edgeEnergy3x3"],r["edgeEnergy3x3"])),3)) for r in analyses]
            paths.append(image)
        result["images"]=list(map(str,paths))
        return result
    if name=="site_survey":
        return survey(call("scan",a))
    memory=Memory(root)
    with memory.db() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS architecture(
            id INTEGER PRIMARY KEY, plan INTEGER, category TEXT, title TEXT, body TEXT,
            preferred INTEGER DEFAULT 0, created TEXT DEFAULT CURRENT_TIMESTAMP)""")
    def record(key):
        with memory.db() as db:
            row=db.execute("SELECT * FROM architecture WHERE id=?",(key,)).fetchone()
        if not row: raise ValueError("Record not found")
        item=dict(row)
        item["body"]=json.loads(item["body"])
        return item
    def save(category,title,body,preferred=False):
        body=json.dumps(body,ensure_ascii=False)
        if len(body)>64000: raise ValueError("Record is too large")
        with memory.db() as db:
            if preferred:
                db.execute("UPDATE architecture SET preferred=0 WHERE plan=?",(a["plan_id"],))
            cursor=db.execute("INSERT INTO architecture(plan,category,title,body,preferred) VALUES(?,?,?,?,?)",
                          (a.get('plan_id'),category,title,body,int(preferred)))
            return cursor.lastrowid
    def attach(names):
        saved=[]
        directory=root/"gallery"
        directory.mkdir(exist_ok=True)
        if directory.resolve()!=root.resolve()/"gallery": raise ValueError("Invalid gallery directory")
        used=sum(p.stat().st_size for p in directory.glob("*.png"))
        for n in names:
            p=safe(root,"images",n)
            if p.suffix!=".png": raise ValueError("Attach original PNG captures")
            blob=p.read_bytes()
            filename=sha256(blob).hexdigest()+".png"
            dest=directory/filename
            if not dest.exists():
                used+=len(blob)
                if used>256*1024*1024: raise ValueError("Archive the gallery before adding images")
                with dest.open("xb") as stream: stream.write(blob)
            saved.append(filename)
        return saved
    if name=="architecture_memory":
        if "id" in a:
            row=record(a["id"])
            if a.get("images"): row["images"]=[str(safe(root,"gallery",n)) for n in row["body"].get("gallery",[])]
            return row
        filters=[]; values=[]
        for k,field in [("category","category"),("plan_id","plan")]:
            if k in a: filters.append(field+"=?");values.append(a[k])
        if "query" in a:
            filters.append("instr(lower(title||' '||body),lower(?))>0")
            values.append(a["query"])
        sql="SELECT id,plan,category,title,preferred,created FROM architecture"
        if filters:sql+=" WHERE "+" AND ".join(filters)
        with memory.db() as db:
            rows=db.execute(sql+" ORDER BY preferred DESC,id DESC LIMIT ?",values+[a.get("limit",15)])
            return {"items":[dict(v) for v in rows]}
    if name=="architecture_plan":
        box={k:a[k] for k in _BOX}
        scan=call("scan",box)
        mode=a.get("mode","quality")
        style=a["style"].lower().replace(" ","_")
        mass,palette=STYLES.get(style,("Name the main volume, subordinate wing and unbuilt courtyard before filling.", "stone_bricks spruce_planks glass"))
        dx,dy,dz=[v-u+1 for u,v in zip(a["min"],a["max"])]
        bay=max(3,min(7,dx//3|1))
        decisions={"silhouette":mass,"scale":f"{dx} by {dz} site. Reserve {dy} blocks of height. Test {bay}-block bays.",
          "depth":"Recess glazing one block behind the frame. Read the outline from the entry and rear corners.",
          "access":"Trace a two-block-high walk from the public threshold through the occupied floor and stair.",
          "roof":"Check eave clearance, ridge alignment and transitions from above.",
          "interior":"Lay out circulation before placing activity clusters and storage.",
          "landscape":"Extend paths to the site edge. Leave an open approach and soften the rear boundary.",
          "lighting":"Pair task light with a lower intensity route. Recheck the facade after sunset."}
        decisions.update(a.get("decisions",{}))
        body=dict(box=box,style=style,palette=a.get("palette",palette.split()),survey=survey(scan),mode=mode,
                  decisions=decisions,review=MODES[mode],weights={k:a.get("weights",{}).get(k,1) for k in RUBRIC},
                  references=[study(safe(root,"references",p)) for p in a.get("references",[])])
        return {"plan_id":save("plan",a["objective"],body),**body}
    if "plan_id" in a:
        entry=record(a["plan_id"])
        if entry["category"]!="plan":raise ValueError("Expected an architecture plan")
        plan=entry["body"]
    if name=="catalog_detail":
        body=dict(notes=a["notes"],gallery=attach(a.get("images",[])))
        if "min" in a or "max" in a:
            from .engine import Engine
            body["blueprint_id"]=Engine(root,call).execute("remember_component",dict(min=a["min"],max=a["max"],objective=a["title"]))["id"]
        return {"id":save(a["category"],a["title"],body),**body}
    if name=="architecture_check":
        scan=call("scan",plan["box"])
        out=dict(measured=survey(scan),reviewPriority=sorted([k for k,v in plan["weights"].items() if v],key=lambda k:-plan["weights"][k]))
        if "expected" in a:out["placement"]=call("verify_blocks",{"blocks":a["expected"]})
        if "probes" in a:out["lighting"]=call("light_samples",{"positions":a["probes"]})
        if "start" in a and "end" in a:
            out["routeApproximation"]={"steps":route(scan,a["start"],a["end"]),"rule":"Two air cells over occupied non-liquid support, one-block elevation changes. Verify doors, headroom and collision in a walkthrough."}
        return out
    if name=="architecture_review":
        if not a["images"]: raise ValueError("Inspect and attach at least one real capture")
        if a.get("preferred") and not a.get("checkpoint"): raise ValueError("Checkpoint the preferred design first")
        if "checkpoint" in a and a["checkpoint"] not in call("checkpoints",{})["names"]: raise ValueError("Unknown checkpoint")
        body={k:v for k,v in a.items() if k not in ("images","preferred")}
        if "related_test" in a: body["testPassed"]=memory.fetch(a["related_test"])[0]["verified"]
        body.update(gallery=attach(a["images"]),measured=survey(call("scan",plan["box"])))
        return {"id":save("review",a["stage"],body,a.get("preferred",False)),**body}
    raise ValueError(name)
