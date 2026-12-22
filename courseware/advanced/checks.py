class BatchTests(unittest.TestCase):
    def test_stream(self):
        import replay, json
        line = json.dumps({"id": "x", "payload": SAMPLE})
        def feed():
            yield line
            raise RuntimeError("interrupted")
        rows = iter(replay.run_lines(feed()))
        self.assertEqual(next(rows), {"id": "x", "ok": True, "result": EXPECTED})
        with self.assertRaises(RuntimeError):
            next(rows)

    def test_recovery(self):
        import replay, json
        line = json.dumps({"id": "x", "payload": SAMPLE})
        rows = list(replay.run_lines(["", "{", line, line, '{"id":"y","payload":{}}', line.replace('"x"', '"z"', 1)]))
        self.assertEqual([r.get("error") for r in rows], ["invalid", None, "duplicate", "domain", None])
        self.assertEqual(rows[-1]["result"], EXPECTED)

    def test_publish(self):
        import tempfile, subprocess, json
        from pathlib import Path
        with tempfile.TemporaryDirectory() as folder:
            source, target = Path(folder)/"data", Path(folder)/"out"
            source.write_text(json.dumps({"id":"x","payload":SAMPLE}), encoding="utf8")
            cmd = [sys.executable, "-S", "-B", "repo/replay.py", str(source)]
            for _ in range(2):
                subprocess.run(cmd + [str(target)], check=True, capture_output=True)
                self.assertEqual(json.loads(target.read_text(encoding="utf8"))["result"], EXPECTED)
            self.assertNotEqual(subprocess.run(cmd + [str(source)], capture_output=True).returncode, 0)
            self.assertEqual(json.loads(source.read_text(encoding="utf8"))["payload"], SAMPLE)
