import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import configure
from bridge import server


class ConsentTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        for setting in (patch.object(configure, "BASE", self.root),
                        patch.object(server, "DATA", self.root / "data")):
            setting.start()
            self.addCleanup(setting.stop)

    def test_opt_in(self):
        with self.assertRaisesRegex(RuntimeError, "Lab access disabled"):
            server.execute("lab_open", {})
        configure.permission("enabled", True)
        with patch.object(server.lifecycle, "call", return_value={"mode": "visual"}):
            self.assertEqual(server.execute("lab_open", {}), {"mode": "visual"})
        with self.assertRaisesRegex(RuntimeError, "Image access disabled"):
            server.execute("camera", {"dashboard": True})
        configure.permission("images", True)
        (self.root / "data/images").mkdir()
        self.assertTrue(server.permission('images'))
        configure.permission("images", False)
        self.assertFalse(server.permission("images"))
        configure.permission("enabled", False)
        self.assertFalse(server.permission("enabled"))

    def test_no_mcp_reset(self):
        self.assertNotIn("reset_stop", server.VALIDATORS)

    def test_unmarked_world(self):
        world = self.root / "lab/saves/RedstoneAI-Lab"
        world.mkdir(parents=True)
        with self.assertRaisesRegex(ValueError, "Unmarked save"):
            configure.permission("enabled", True)
        self.assertFalse(server.permission("enabled"))

