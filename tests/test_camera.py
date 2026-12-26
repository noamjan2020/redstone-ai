"""Geometry, schema, retention and framing tests. The RPC double supplies only test patterns."""
from __future__ import annotations

import itertools
import math
from pathlib import Path
import tempfile
import unittest

import fastjsonschema
from PIL import Image
from bridge import camera, visuals

BOX={"min":[-6,20,-8],"max":[7,30,4]}
VALIDATE={t["name"]:fastjsonschema.compile(t["inputSchema"]) for t in camera.TOOLS}


class CameraTest(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        # Windows runners may return a short TEMP alias. Match the resolved image directory.
        self.root=Path(folder.name).resolve()
        self.images=self.root/"images"
        self.images.mkdir()
        self.state={"width":320,"height":180,"x":0,"y":28,"z":12,"yaw":180,"pitch":0,
                    "fov":70,"time":"world","hide_player":True,"active":False}
        self.calls=[]

    def renderer(self,name,args):
        self.assertEqual(name,"capture")
        self.calls.append(args)
        if args["action"]=="state": return dict(self.state)
        if args["action"]=="release":
            self.state["active"]=False
            return dict(self.state)
        for key,low,high in (("x",-80,80),("y",-5,135),("z",-80,80),
                             ("fov",20,110),("yaw",-360,360),("pitch",-90,90)):
            self.assertTrue(low<=args[key]<=high)
        if args["action"]=="live":
            self.state.update({k:args[k] for k in args if k in self.state})
            self.state["active"]=True
            return dict(self.state)
        self.assertEqual(args["action"],"capture")
        p=self.images/f"fixture-{len(self.calls)}.png"
        with Image.new("RGB",(320,180),(len(self.calls),50,220)) as test_pattern:
            test_pattern.save(p)
        return {"source":"test pattern","image":str(p),"width":320,"height":180}

    def send(self,tool,**args):
        VALIDATE[tool](args)
        return visuals.execute(tool,args,self.renderer,self.root)

    def test_framing_keeps_all_corners_visible(self):
        box=camera._box(BOX)
        target=camera._center(box)
        for angle,elev,fov,aspect in itertools.product((0,31,-93,170),(-20,0,33,90),(32,66,98),(0.83,1.78)):
            with self.subTest(angle=angle,elevation=elev,fov=fov,aspect=aspect):
                distance=camera._fit(box,angle,elev,fov,aspect,1.12)
                outward,right,up=camera._basis(angle,elev)
                for corner in itertools.product(*[(a,b+1) for a,b in zip(*box)]):
                    offset=[x-y for x,y in zip(corner,target)]
                    depth=distance-camera._dot(offset,outward)
                    span=depth*math.tan(math.radians(fov/2))
                    self.assertGreater(span,abs(camera._dot(offset,up))*1.12)
                    self.assertGreater(span*aspect,abs(camera._dot(offset,right))*1.12)

    def test_targets_and_eye_axes(self):
        shot=self.send("capture_view",**BOX,view="top",time="night")
        self.assertEqual((shot["pose"]["pitch"],shot["pose"]["time"]),(90,"night"))
        self.assertEqual(shot["pose"]["minX"],-6)
        frame=self.send("capture_closeup",block=[0,21,0],view="front")
        self.assertAlmostEqual(frame["pose"]["x"],0.5)
        self.assertAlmostEqual(frame["pose"]["z"],3.1)
        self.assertEqual(frame["pose"]["fov"],42)
        frame=self.send("capture_view",position=[0,32,0],target=[1,32,0])
        self.assertEqual(frame["pose"]["yaw"],-90)
        self.assertEqual(self.send("capture_view")["pose"]["fov"],70)
        self.assertEqual(self.send("capture_view",x=-70,y=-2,z=78,yaw=150,pitch=0)["pose"]["y"],-2)

    def test_series(self):
        orbit=self.send("capture_orbit",**BOX,count=6,sweep=180,elevation=8)
        self.assertEqual(len(orbit["images"]),6)
        self.assertEqual(orbit["frames"][-1]["label"],"orbit 180 deg")
        frames=self.send("capture_architectural_views",**BOX,views=["front","rear_left","front"])
        self.assertEqual(len(frames["images"]),2)
        room=self.send("inspect_interior",**BOX,count=4)
        self.assertAlmostEqual(room["frames"][0]["pose"]["y"],21.62)
        self.assertEqual(len(room["images"]),4)
        walk=self.send("capture_walkthrough",points=[{"position":[0,21,1]},{"position":[2,21,1]}],eye_height=1.62)
        for frame in walk["frames"]:
            self.assertEqual(frame["pose"]["yaw"],-90)
            self.assertAlmostEqual(frame["pose"]["y"],22.62)

    def test_live_camera(self):
        self.send("set_camera_position",position=[2,27,3])
        self.send("set_camera_rotation",yaw=30,pitch=10)
        self.send("set_camera_fov",fov=45)
        self.assertEqual((self.state["x"],self.state["yaw"],self.state["fov"]),(2,30,45))
        self.send("focus_camera",block=[2,22,0])
        self.assertEqual(self.state["y"],27)
        self.send("cinematic_camera",**BOX,speed=4)
        self.assertEqual(self.calls[-1]["speed"],4)
        self.assertFalse(self.send("cinematic_camera",enabled=False)["active"])
        self.assertFalse(self.send("release_camera")["active"])

    def test_comparison_roundtrip(self):
        before=self.send("capture_before_after",phase="before",name="Revision1",**BOX,time="sunset")
        after=self.send("capture_before_after",phase="after",name="Revision1")
        self.assertEqual(after["frames"][1]["pose"],before["pose"])
        self.assertTrue(after["same_resolution"])
        self.assertEqual(after["images"][0],before["image"])
        self.assertNotEqual(Path(before["image"]).read_bytes(),Path(after["images"][1]).read_bytes())
        self.assertTrue(all(Path(p).parent==self.images for p in after["images"]))
        with self.assertRaises(ValueError): self.send("capture_before_after",phase="before",name="Revision1",**BOX)
        with self.assertRaises(ValueError): self.send("capture_before_after",phase="after",name="Revision1",fov=30)
        with self.assertRaises(ValueError): self.send("capture_before_after",phase="after",name="missing")

    def test_cylindrical_strip_order(self):
        pano=self.send("capture_panorama",position=[0,25,0],faces=True)
        self.assertEqual(len(pano["images"]),5)
        with Image.open(pano["images"][0]) as strip:
            self.assertGreater(strip.width,strip.height*4)
            for i,path in enumerate(pano["images"][1:]):
                with Image.open(path) as source:
                    self.assertEqual(strip.getpixel((int((i+0.5)*strip.width/4),strip.height//2)),source.getpixel((160,90)))

    def test_invalid_shots_rejected_before_any_rendering(self):
        for invalid in ({"position":[0,20,0],"target":[0,20,0]}, {"y":20}, {"x":1,"y":20,"z":1,"view":"top"},
                        {"min":[0,17,0]}, {"position":[0,20,-81]}, {**BOX,"target":[0,20,0]}):
            with self.assertRaises((ValueError,fastjsonschema.JsonSchemaException)):
                self.send("capture_view",**invalid)
        with self.assertRaises(ValueError): self.send("capture_orbit",**BOX,distance=140)
        with self.assertRaises(ValueError): self.send("capture_walkthrough",points=[{"position":[0,22,0]},{"position":[0,135,2]}],eye_height=1)
        with self.assertRaises(ValueError): self.send("focus_camera",position=[0,20,4])
        with self.assertRaises(fastjsonschema.JsonSchemaException): self.send("capture_before_after",phase="after",name="../x")
        self.assertFalse(any(row["action"]=="capture" for row in self.calls))
