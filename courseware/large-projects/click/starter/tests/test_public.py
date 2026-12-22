import json
import tempfile
import unittest
from pathlib import Path
from click.testing import CliRunner
from app.cli import cli
from app.graph import plan


class PublicTests(unittest.TestCase):
    def test_click_help(self):
        result = CliRunner().invoke(cli, ["--help"])
        self.assertEqual(result.exit_code, 0)
        self.assertIn("plan", result.output)

    def test_dag(self):
        self.assertEqual(plan({"a": {"deps": []}, "b": {"deps": ["a"]}}, ["b"]), ["a", "b"])

    def test_copy_cli(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "input.txt").write_bytes(b"hello")
            manifest = {"tasks": {"copy": {"deps": [], "action": "copy", "inputs": [{"file": "input.txt"}], "output": "out/result.txt"}}}
            (root / "workflow.json").write_text(json.dumps(manifest))
            args = ["--workspace", str(root), "run", "copy"]
            first = CliRunner().invoke(cli, args)
            self.assertEqual(first.exit_code, 0, first.output)
            self.assertEqual((root / "out/result.txt").read_bytes(), b"hello")
            second = CliRunner().invoke(cli, args)
            self.assertEqual(json.loads(second.output), {"executed": [], "cached": ["copy"]})
