"""Architecture storage and measurements. Tiny synthetic color patterns keep tests independent of gallery files."""
import tempfile, unittest
from PIL import Image
from pathlib import Path
from bridge import architect, server, camera

class ArchitectureTests(unittest.TestCase):
    def setUp(self):
        space=tempfile.TemporaryDirectory()
        self.addCleanup(space.cleanup)
        self.root=Path(space.name)
        for name in ["images","references"]:
            (self.root/name).mkdir()
        self.region={"min":[0,20,0],"max":[2,22,0]}
        self.scan={**self.region,"tick":3,"palette":["minecraft:stone","minecraft:air"],"runs":[[3,0],[6,1]]}

    def invoke(self,name,**args):
        server.VALIDATORS[name](args)
        def read(tool,a):
            if tool=="scan":return self.scan
            if tool=="checkpoints":return {"names":["Stable"]}
            raise AssertionError(tool)
        return architect.execute(name,args,read,self.root)

    def copy(self,name,folder):
        width = {"Gate-before.png": 8, "Gate-after.png": 39, "Gate-sunset.png": 61}[name]
        with Image.new("RGB", (72, 72), "navy") as image:
            image.paste("gold", (0, 0, width, 72))
            image.save(self.root/folder/name)
        return name

    def test_two_reference_comparison(self):
        refs=[self.copy(x,"references") for x in ["Gate-before.png","Gate-sunset.png"]]
        test=self.copy("Gate-after.png","images")
        result=self.invoke("reference_study",files=refs,compare=test)
        self.assertEqual(len(result["images"]),3)
        self.assertEqual(len(result["references"]),2)
        self.assertTrue(all(i["edgeDistributionL1"]>0 for i in result["measuredDifferences"]))
        self.assertEqual(len(result["render"]["edgeEnergy3x3"]),9)
        self.assertAlmostEqual(sum(row["share"] for row in result["render"]["palette"]),1,places=2)

    def test_approved_history_and_weighting(self):
        plan=self.invoke("architecture_plan",objective="Review",style="custom",mode="master",weights={"function":5},**self.region)
        result=self.invoke("architecture_check",plan_id=plan["plan_id"],start=[0,21,0],end=[2,21,0])
        self.assertEqual(result["reviewPriority"][0],"function")
        self.assertEqual(result["routeApproximation"]["steps"],2)
        image=self.copy("Gate-after.png","images")
        review={"plan_id":plan["plan_id"],"stage":"Second pass","preferred":True,"images":[image],"observations":"Inspect both supports."}
        with self.assertRaises(ValueError):self.invoke("architecture_review",**review)
        row=self.invoke("architecture_review",**review,checkpoint="Stable")
        entry=self.invoke("architecture_memory",id=row["id"],images=True)
        self.assertEqual(Path(entry["images"][0]).read_bytes(),(self.root/"images"/image).read_bytes())
        self.assertEqual(self.invoke("architecture_memory",query="supports")["items"][0]["id"],row["id"])

    def test_invalid_reference_and_disconnected_cell(self):
        with self.assertRaises(ValueError):architect.safe(self.root,"images","../other.png")
        s=architect.survey({**self.scan,"runs":[[3,0],[3,1],[1,0],[2,1]]})
        self.assertEqual(s["isolated"],[[0,22,0]])

    def test_implicit_lens_while_sprinting(self):
        s=camera._state(lambda *_:dict(width=1920,height=1009,fov=117.0,yaw=820))
        self.assertEqual((s["fov"],s["yaw"]),(110,100))

    def test_styles_modes_tools(self):
        self.assertGreaterEqual(len(architect.STYLES),13)
        self.assertEqual(set(architect.MODES),{"fast","quality","master","live"})
        self.assertEqual(len(server.TOOLS),len(server.VALIDATORS))
        self.assertEqual(len(server.dispatch({"method":"tools/list"})["tools"]),76)
