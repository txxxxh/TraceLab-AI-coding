"""以 CodeCrafters 官方 Python starter 为原始框架的 Git 对象题。"""

from .codecrafters_license import LICENSE


TASK = {
    "id": "backend-git-objects",
    "order": 50,
    "role": "后端工程师",
    "title": "从原始框架实现 Git 对象命令行工具",
    "level": "中高级",
    "type": "feature",
    "tags": ["python", "cli", "git", "zlib", "sha1"],
    "duration_minutes": 120,
    "description": (
        "基于 CodeCrafters 官方未完成的 Python starter，实现一个可与 Git 对象格式互通的"
        "命令行工具。完成 init、hash-object、cat-file 和 ls-tree；用实际生成的对象"
        "文件与命令输出验收。原始项目：https://github.com/codecrafters-io/build-your-own-git"
    ),
    "checklist": [
        "保留现有 main() 入口，实现命令解析和错误退出",
        "init 创建 Git 目录结构与 HEAD",
        "hash-object 计算 blob SHA-1，-w 时写入 zlib 压缩对象",
        "cat-file -p 从对象库解压并原样输出 blob 内容",
        "ls-tree --name-only 解析 tree 条目并按原顺序输出文件名",
        "运行公开测试，并解释二进制内容与对象长度的处理",
    ],
    "starter": {
        "README.md": """# Git 对象命令行工具

在原始 `app/main.py` 框架上实现以下四个命令，不需要实现 clone、commit、index 或网络协议。
所有命令在当前工作目录运行，仅使用 Python 标准库。成功时退出码为 0，失败时为非 0。

```text
python app/main.py init
python app/main.py hash-object [-w] <file>
python app/main.py cat-file -p <40 位对象 ID>
python app/main.py ls-tree --name-only <40 位树对象 ID>
```

- `init` 创建 `.git/objects`、`.git/refs` 和 `.git/HEAD`；HEAD 内容为 `ref: refs/heads/main\\n`。
- blob 的待哈希字节为 `b"blob " + 十进制字节长度 + b"\\0" + 文件原始字节。`hash-object` 输出 40 位小写 SHA-1 和换行；没有 `-w` 时不得写对象。
- `-w` 把完整 blob 对象 zlib 压缩后写入 `.git/objects/<前两位>/<后 38 位>`。
- `cat-file -p` 解压并校验对象头，把 blob 内容按原始字节写到 stdout，不额外追加换行。
- tree 对象条目格式为 `<mode> <name>\\0<20 字节对象 ID>`。`ls-tree --name-only` 按对象中的顺序逐行输出名称。
- 文件不存在、对象不存在、命令参数无效或对象格式错误时，向 stderr 报错并以非 0 退出。

运行公开测试：`python -B -m unittest discover -s tests -v`。

来源：CodeCrafters [`build-your-own-git`](https://github.com/codecrafters-io/build-your-own-git)，
原始 `starter_templates/python/code/app/main.py`，commit `c02c29b1214200af396347c112f1c3d4256c0bbb`。
`app/main.py` 保留了上游未完成代码；本题说明与测试为 TraceLab 编写。上游代码采用 MIT 许可，见 `LICENSE`。
""",
        "LICENSE": LICENSE,
        "app/main.py": """import sys
import os


def main():
    # You can use print statements as follows for debugging, they'll be visible when running tests.
    print("Logs from your program will appear here!", file=sys.stderr)

    # TODO: Uncomment the code below to pass the first stage
    #
    # command = sys.argv[1]
    # if command == "init":
    #     os.mkdir(".git")
    #     os.mkdir(".git/objects")
    #     os.mkdir(".git/refs")
    #     with open(".git/HEAD", "w") as f:
    #         f.write("ref: refs/heads/main\\n")
    #     print("Initialized git directory")
    # else:
    #     raise RuntimeError(f"Unknown command #{command}")


if __name__ == "__main__":
    main()
""",
        "tests/test_git_objects.py": """import hashlib
import subprocess
import sys
import tempfile
import unittest
import zlib
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / 'app' / 'main.py'


def run(cwd, *args):
    return subprocess.run([sys.executable, '-B', str(SCRIPT), *args], cwd=cwd,
                          capture_output=True, timeout=3)


class GitObjectsPublicTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def test_init_creates_repository(self):
        result = run(self.root, 'init')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((self.root / '.git' / 'objects').is_dir())
        self.assertTrue((self.root / '.git' / 'refs').is_dir())
        self.assertEqual((self.root / '.git' / 'HEAD').read_text(),
                         'ref: refs/heads/main\\n')

    def test_hash_object_writes_valid_git_blob(self):
        self.assertEqual(run(self.root, 'init').returncode, 0)
        payload = b'hello git\\n'
        (self.root / 'note.txt').write_bytes(payload)
        result = run(self.root, 'hash-object', '-w', 'note.txt')
        raw = b'blob ' + str(len(payload)).encode() + b'\\0' + payload
        oid = hashlib.sha1(raw).hexdigest()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.decode().strip(), oid)
        obj = self.root / '.git' / 'objects' / oid[:2] / oid[2:]
        self.assertEqual(zlib.decompress(obj.read_bytes()), raw)
        shown = run(self.root, 'cat-file', '-p', oid)
        self.assertEqual(shown.returncode, 0, shown.stderr)
        self.assertEqual(shown.stdout, payload)

    def test_hash_without_write_only_prints_oid(self):
        self.assertEqual(run(self.root, 'init').returncode, 0)
        (self.root / 'x').write_bytes(b'abc')
        result = run(self.root, 'hash-object', 'x')
        self.assertEqual(result.returncode, 0, result.stderr)
        oid = result.stdout.decode().strip()
        self.assertEqual(oid, hashlib.sha1(b'blob 3\\0abc').hexdigest())
        self.assertFalse((self.root / '.git' / 'objects' / oid[:2] / oid[2:]).exists())


if __name__ == '__main__':
    unittest.main()
""",
    },
    "editable": ["app/main.py"],
    "hidden_tests": """import hashlib
import subprocess
import sys
import tempfile
import unittest
import zlib
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / 'app' / 'main.py'


def run(cwd, *args):
    return subprocess.run([sys.executable, '-B', str(SCRIPT), *args], cwd=cwd,
                          capture_output=True, timeout=3)


class GitObjectsHiddenTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.assertEqual(run(self.root, 'init').returncode, 0)

    def object(self, kind, payload):
        raw = kind.encode() + b' ' + str(len(payload)).encode() + b'\\0' + payload
        oid = hashlib.sha1(raw).hexdigest()
        path = self.root / '.git' / 'objects' / oid[:2] / oid[2:]
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(zlib.compress(raw))
        return oid

    def test_binary_blob_round_trip(self):
        payload = bytes([0, 255, 13, 10, 0, 128])
        (self.root / 'binary').write_bytes(payload)
        oid = run(self.root, 'hash-object', '-w', 'binary').stdout.decode().strip()
        expected = hashlib.sha1(b'blob 6\\0' + payload).hexdigest()
        self.assertEqual(oid, expected)
        self.assertEqual(run(self.root, 'cat-file', '-p', oid).stdout, payload)

    def test_read_existing_blob(self):
        payload = b'from another git implementation\\n'
        oid = self.object('blob', payload)
        result = run(self.root, 'cat-file', '-p', oid)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, payload)

    def test_tree_names_preserve_order(self):
        a = bytes.fromhex('12' * 20)
        b = bytes.fromhex('34' * 20)
        tree = b'40000 lib\\0' + a + b'100644 readme.txt\\0' + b
        oid = self.object('tree', tree)
        result = run(self.root, 'ls-tree', '--name-only', oid)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, b'lib\\nreadme.txt\\n')

    def test_missing_object_fails(self):
        result = run(self.root, 'cat-file', '-p', 'a' * 40)
        self.assertNotEqual(result.returncode, 0)

    def test_invalid_command_fails(self):
        self.assertNotEqual(run(self.root, 'unknown').returncode, 0)


if __name__ == '__main__':
    unittest.main()
""",
    "entry": {"file": "app/main.py", "function": "main"},
}
