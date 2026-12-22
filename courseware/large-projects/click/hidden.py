import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from click.testing import CliRunner
from app.actions import render
from app.cache import fingerprint
from app.cli import cli
from app.config import resolve_variables
from app.graph import plan
from app.manifest import safe_path, validate
from app.publish import publish
from app.runner import run


def task(action, inputs, output, deps=()):
    return {"action": action, "inputs": inputs, "output": output, "deps": list(deps)}


class WorkflowWorkloads(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)

    def write(self, path, data):
        output = self.root / path
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(data)

    def test_profile_resolution(self):
        manifest = {"vars": {"A": "base", "B": "base"}, "profiles": {
            "parent": {"vars": {"A": "parent", "C": "parent"}},
            "child": {"extends": "parent", "vars": {"C": "child"}}}}
        original = json.dumps(manifest)
        actual = resolve_variables(manifest, "child", {"FLOW_A": "env", "PATH": "ignore"},
                                   ["A=cli=on", "B=", "A=final"])
        self.assertEqual(actual, {"A": "final", "B": "", "C": "child"})
        self.assertEqual(json.dumps(manifest), original)
        with self.assertRaises(ValueError):
            resolve_variables(manifest, "missing", {}, [])
        with self.assertRaises(ValueError):
            resolve_variables(manifest, None, {}, ["not-an-assignment"])
        with self.assertRaises(ValueError):
            resolve_variables({"profiles": {"a": {"extends": "b"}, "b": {"extends": "a"}}}, "a", {}, [])

    def test_dag_shared_and_lexical_order(self):
        tasks = {"z": {"deps": []}, "c": {"deps": ["a"]}, "b": {"deps": ["a"]},
                 "a": {"deps": []}, "out": {"deps": ["b", "c"]}}
        self.assertEqual(plan(tasks, ["z", "out", "b"]), ["a", "b", "c", "out", "z"])
        self.assertEqual(plan(tasks, []), [])
        with self.assertRaises(ValueError):
            plan(tasks, ["unknown"])
        with self.assertRaises(ValueError):
            plan({**tasks, "x": {"deps": ["y"]}, "y": {"deps": ["x"]}}, ["out"])

    def test_actions(self):
        self.assertEqual(render("copy", [b"\x00\xff"], {}), b"\x00\xff")
        self.assertEqual(render("concat", [b"b", b"\x00", b"b"], {}), b"b\x00b")
        self.assertEqual(render("json_merge", [b'{"a":{"x":1},"b":2}', b'{"a":{"y":3}}'], {}), b'{"a":{"y":3},"b":2}')
        self.assertEqual(render("template", [b"${NAME}/$NAME/$$"], {"NAME": "test"}), b"test/test/$")
        with self.assertRaises(ValueError):
            render("template", [b"$MISSING"], {})
        with self.assertRaises(ValueError):
            render("json_merge", [b'{"x":NaN}'], {})
        with self.assertRaises(ValueError):
            render("json_merge", [b"[]"], {})

    def test_manifest_conflicts(self):
        good = task("copy", [{"file": "input"}], "out/a")
        for bad in (task("copy", [{"file": "input"}], "out/a"),
                    task("copy", [{"task": "a"}], "out/b"),
                    task("copy", [{"file": "out/a"}], "out/b"),
                    task("copy", [], "out/b"),
                    task("unknown", [{"file": "input"}], "out/b"),
                    task("copy", [{"file": "input"}], "out/b", ["missing"])):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    validate({"tasks": {"a": good, "b": bad}}, self.root)

    def test_path_validation(self):
        self.assertEqual(safe_path(self.root, "sub/file"), self.root / "sub/file")
        for path in ("../outside", "/absolute", "C:/elsewhere", "a\\b", "a//b", ".", ".flowcache.json"):
            with self.subTest(path=path):
                with self.assertRaises(ValueError):
                    safe_path(self.root, path)
        link = self.root / "link"
        try:
            link.symlink_to(self.root, target_is_directory=True)
        except OSError:
            self.skipTest("symlinks not available")
        with self.assertRaises(ValueError):
            safe_path(self.root, "link/file")

    def test_fingerprint_boundaries_and_order(self):
        definition = task("concat", [{"file": "a"}, {"file": "b"}], "out")
        a = fingerprint(definition, [b"ab", b"c"], [], {"A": "a", "B": "b"})
        self.assertEqual(len(a), 64)
        self.assertEqual(a, fingerprint(definition, [b"ab", b"c"], [], {"B": "b", "A": "a"}))
        self.assertNotEqual(a, fingerprint(definition, [b"a", b"bc"], [], {"A": "a", "B": "b"}))
        self.assertNotEqual(a, fingerprint(definition, [b"ab", b"c"], [b"dep"], {"A": "a", "B": "b"}))

    def test_incremental_workload(self):
        self.write("source", b"shared")
        tasks = {"base": task("copy", [{"file": "source"}], "out/base")}
        targets = []
        for i in range(40):
            name = f"branch-{i:02d}"
            final = f"final-{i:02d}"
            self.write(f"inputs/{i}", str(i).encode())
            tasks[name] = task("concat", [{"task": "base"}, {"file": f"inputs/{i}"}], f"out/{name}", ["base"])
            tasks[final] = task("copy", [{"task": name}], f"out/{final}", [name])
            targets.append(final)
        manifest = {"tasks": tasks}
        with patch("app.runner.render", wraps=render) as actions:
            cold = run(self.root, manifest, targets, {})
            self.assertEqual(len(cold["executed"]), 81)
            self.assertEqual(actions.call_count, 81)
            actions.reset_mock()
            hot = run(self.root, manifest, list(reversed(targets)), {})
            self.assertEqual(hot["executed"], [])
            self.assertEqual(len(hot["cached"]), 81)
            self.assertEqual(actions.call_count, 0)
            source = self.root / "inputs/17"
            before = source.stat()
            source.write_bytes(b"changed")
            os.utime(source, ns=(before.st_atime_ns, before.st_mtime_ns))
            partial = run(self.root, manifest, targets, {})
            self.assertEqual(partial["executed"], ["branch-17", "final-17"])
            self.assertEqual(actions.call_count, 2)
            self.assertEqual((self.root / "out/final-17").read_bytes(), b"sharedchanged")
            actions.reset_mock()
            (self.root / "out/branch-17").unlink()
            recovery = run(self.root, manifest, targets, {})
            self.assertEqual(recovery["executed"], ["branch-17"])
            self.assertEqual(actions.call_count, 1)
        record = json.loads((self.root / ".flowcache.json").read_text())
        self.assertEqual(record["final-17"]["output_hash"], hashlib.sha256(b"sharedchanged").hexdigest())

    def test_failure_does_not_clobber(self):
        self.write("source", b"$NAME")
        self.write("out/first", b"old")
        manifest = {"tasks": {
            "first": task("template", [{"file": "source"}], "out/first"),
            "second": task("copy", [{"task": "first"}], "out/second", ["first"])}}
        with self.assertRaises(ValueError):
            run(self.root, manifest, ["second"], {})
        self.assertEqual((self.root / "out/first").read_bytes(), b"old")
        self.assertFalse((self.root / "out/second").exists())
        result = run(self.root, manifest, ["second"], {"NAME": "new"})
        self.assertEqual(result["executed"], ["first", "second"])
        self.write(".flowcache.json", b"corrupted")
        self.assertEqual(run(self.root, manifest, ["second"], {"NAME": "new"})["executed"], ["first", "second"])

    def test_atomic_publish(self):
        self.write("file", b"previous")
        with patch("os.replace", side_effect=OSError("injected")):
            with self.assertRaises(OSError):
                publish(self.root / "file", b"new")
        self.assertEqual((self.root / "file").read_bytes(), b"previous")
        self.assertEqual(list(self.root.iterdir()), [self.root / "file"])

    def test_cli_real_commands(self):
        self.write("src", b"$NAME")
        manifest = {"vars": {"NAME": "default"}, "tasks": {"x": task("template", [{"file": "src"}], "out")}}
        self.write("workflow.json", json.dumps(manifest).encode())
        runner = CliRunner()
        args = ["--workspace", str(self.root), "--set", "NAME=cli"]
        planned = runner.invoke(cli, args + ["plan", "x"], env={"FLOW_NAME": "env"})
        self.assertEqual(planned.exit_code, 0, planned.output)
        self.assertEqual(json.loads(planned.output), ["x"])
        self.assertFalse((self.root / "out").exists())
        self.assertFalse((self.root / ".flowcache.json").exists())
        result = runner.invoke(cli, args + ["run", "x"])
        self.assertEqual(result.exit_code, 0, result.output)
        self.assertEqual((self.root / "out").read_bytes(), b"cli")
        invalid = runner.invoke(cli, args + ["run", "missing"])
        self.assertNotEqual(invalid.exit_code, 0)
        self.assertIn("missing", invalid.output.lower())
