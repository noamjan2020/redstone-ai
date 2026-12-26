"""Pure projection/PNG tests. Fixtures test display logic only, never Minecraft behavior."""
import json
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from bridge import visuals


BOX = {"min":[0,16,0], "max":[4,17,2]}


def fixture():
    return {**BOX, "tick":41,
        "palette":["minecraft:air","minecraft:stone","minecraft:lever[powered=true]",
                   "minecraft:redstone_wire[east=side,power=15,west=side]",
                   "minecraft:repeater[delay=1,facing=west,powered=true]",
                   "minecraft:redstone_lamp[lit=true]"],
        "runs":[[15,1],[5,0],[1,2],[2,3],[1,4],[1,5],[5,0]],
        "signals":[[20,15],[21,15],[22,14],[23,15]]}


class VisualTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.root = Path(self.folder.name)
        self.scan = fixture()

    def scan_only(self,name,args):
        self.assertEqual((name,args),("scan",{**BOX,"signals":True}))
        return self.scan

    def render(self,**kwargs):
        result = visuals.execute("diagram",{**BOX,**kwargs},self.scan_only,self.root)
        p = Path(result["image"])
        self.assertEqual(p.parent,self.root.resolve()/"images")
        with Image.open(p) as frame:
            self.assertEqual(frame.format,"PNG")
            self.assertEqual(frame.size,(result["width"],result["height"]))
            self.assertGreater(len(frame.getcolors(100000)),30)
            frame.load()
        return result

    def test_order_and_direct_signal(self):
        data = visuals._decode(self.scan,*visuals._bounds(BOX))
        self.assertEqual(len(data),20)
        self.assertEqual(data[0,16,2],("stone",0))
        self.assertEqual(data[2,17,1][1],14)  # trust the separate server reading
        self.assertNotIn((1,17,2),data)
        self.scan["runs"][-1][0] = 5000000000
        with self.assertRaises(ValueError):
            visuals._decode(self.scan,*visuals._bounds(BOX))

    def test_each_direction(self):
        for view in [*visuals.VIEWS,"exploded"]:
            with self.subTest(view=view):
                result = self.render(view=view,highlight=[[2,17,1]],transparent=True)
                self.assertEqual(result["highlights"][0]["power"],14)
                self.assertEqual(result["blocks"],20)
        with self.assertRaises(ValueError): self.render(layer=18)
        with self.assertRaises(ValueError): self.render(layer=17,highlight=[[2,16,1]])
        with self.assertRaises(ValueError): self.render(view="front",layer=17)
        self.render(view="front",layer=1)
        self.render(view="left",layer=2,depth=2)
        self.render(layer=17,depth=2,signals=False)

    def test_version_diff(self):
        self.render(save_as="before")
        source = self.root/"visuals"/"scan-before.json"
        self.assertEqual(json.loads(source.read_bytes()),fixture())
        self.scan["runs"] = [[14,1],[2,0],[1,1],[3,0],*self.scan["runs"][2:]]
        self.scan["signals"][0][1] = 8
        result=self.render(compare_to="before",layer=17)
        self.assertEqual(result["region_changes"],{"added":1,"removed":1,"changed":1})
        self.assertEqual(result["slice_changes"],{"added":1,"changed":1})
        with self.assertRaises(ValueError): self.render(save_as="before")
        self.assertEqual(json.loads(source.read_bytes()),fixture())
        with self.assertRaises(ValueError): self.render(compare_to="../unsafe")
        with self.assertRaises(ValueError): self.render(save_as="CON.txt")

    def test_camera_axes(self):
        box={"min":[-1,19,-1],"max":[1,21,1]}
        for view,(axis,direction,yaw,pitch) in zip(visuals.VIEWS,[
            ("y",1,180,90),("y",-1,180,-90),("z",1,180,0),("z",-1,0,0),
            ("x",-1,-90,0),("x",1,90,0)]):
            pose=visuals._camera({**box,"view":view,"distance":4})
            self.assertEqual(pose["yaw"],yaw)
            self.assertEqual(pose["pitch"],pitch)
            self.assertEqual(pose[axis], (20.5 if axis=="y" else 0.5)+direction*4)
        for bad in [{"x":0},{"dashboard":True,**BOX},{**box,"distance":100},{"pitch":float("nan"),"x":0,"y":40,"z":0,"yaw":30}]:
            with self.assertRaises(ValueError): visuals._camera(bad)
        def frame(name,args):
            self.assertEqual((name,args),("capture",{"dashboard":True}))
            return {"source":"test-only"}
        self.assertEqual(visuals.execute("camera",{"dashboard":True},frame,self.root)["pose"],{"dashboard":True})

    def test_bounds(self):
        with self.assertRaises(ValueError):
            visuals._bounds({"min":[-48,16,-48],"max":[47,79,47]})
        with self.assertRaises(ValueError):
            visuals._bounds({"min":[0,15,0],"max":[0,16,0]})
        with self.assertRaises(ValueError):
            visuals._bounds({"min":[True,16,0],"max":[0,16,0]})

    def test_preview_limits(self):
        folder = self.root/"images"
        folder.mkdir()
        for i in range(100):
            (folder/f"diagram-{i:032x}.png").touch()
        personal = folder/"test-keep.png"
        personal.touch()
        first = folder/("diagram-" + "0"*32 + ".png")
        visuals._retain(self.root,{"image":str(first)})
        self.assertTrue(first.exists() and personal.exists())
        self.assertEqual(len(list(folder.glob("diagram-*.png"))),96)
