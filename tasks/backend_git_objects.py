"""以 CodeCrafters 官方 Python starter 为原始框架的 Git 对象题。"""

from .codecrafters_license import LICENSE


TASK = {
    "id": "backend-git-objects",
    "order": 50,
    "role": "后端工程师",
    "title": "实现多模块 Git 对象库与工作树快照",
    "level": "中高级",
    "type": "feature",
    "tags": ["python", "cli", "git", "zlib", "sha1"],
    "duration_minutes": 180,
    "description": (
        "基于 CodeCrafters 官方未完成的 Python starter，实现一个可与 Git 对象格式互通的"
        "命令行工具。完成仓库初始化、blob/tree 对象读写和递归工作树快照，"
        "用生成的 Git 对象和端到端命令验收。可编辑入口、命令分发、对象库、"
        "仓库与树处理等五个模块。原始项目：https://github.com/codecrafters-io/build-your-own-git"
    ),
    "checklist": [
        "保留原始 main() 入口，并接入多模块命令分发与错误处理",
        "init 创建 Git 目录结构与 HEAD",
        "hash-object 计算 blob SHA-1，-w 时写入 zlib 压缩对象",
        "cat-file -p 从对象库解压并原样输出 blob 内容",
        "ls-tree --name-only 解析 tree 条目并按原顺序输出文件名",
        "write-tree 递归保存工作目录中的文件与子目录，忽略 .git",
        "验证 Git 对象的字节级兼容性及嵌套目录快照",
        "运行公开测试，并解释二进制内容与对象长度的处理",
    ],
    "starter": {
        "README.md": """# Git 对象命令行工具

在原始 `app/main.py` 框架上实现对象库与工作树快照。`app/cli.py`、`repository.py`、
`objects.py`、`trees.py` 给出可改写的模块边界；全部 `app/` 源码可编辑。
请实现框架中的公开函数：`init_repository(root)`、`object_path(root, oid)`、
`write_object(root, kind, payload)`、`read_object(root, oid)`、`tree_names(payload)`、
`write_worktree(root)`、`run(argv)`。`root` 为 `pathlib.Path`，payload 为 `bytes`；
`read_object` 返回 `(类型字符串, payload)`，`tree_names` 返回名称字符串列表。
需要完成五个命令，不需要实现 clone、commit、index 或网络协议。
用 `python -m app.main` 从任意工作目录调用，仓库源码目录放入 `PYTHONPATH`。
所有命令在当前工作目录运行，仅使用 Python 标准库。成功时退出码为 0，失败时为非 0。

```text
python -m app.main init
python -m app.main hash-object [-w] <file>
python -m app.main cat-file -p <40 位对象 ID>
python -m app.main ls-tree --name-only <40 位树对象 ID>
python -m app.main write-tree
```

- `init` 创建 `.git/objects`、`.git/refs` 和 `.git/HEAD`；HEAD 内容为 `ref: refs/heads/main\\n`。
- blob 的待哈希字节为 `b"blob " + 十进制字节长度 + b"\\0" + 文件原始字节。`hash-object` 输出 40 位小写 SHA-1 和换行；没有 `-w` 时不得写对象。
- `-w` 把完整 blob 对象 zlib 压缩后写入 `.git/objects/<前两位>/<后 38 位>`。
- `cat-file -p` 解压并校验对象头，把 blob 内容按原始字节写到 stdout，不额外追加换行。
- tree 对象条目格式为 `<mode> <name>\\0<20 字节对象 ID>`。`ls-tree --name-only` 按对象中的顺序逐行输出名称。
- `write-tree` 递归读取当前目录，排除 `.git`，为普通文件保存 blob，为非空子目录保存 tree，最终保存根 tree 并输出其 ID。树条目按文件名 UTF-8 字节序排序；普通文件模式 `100644`，目录模式 `40000`。空目录不产生条目。
- 文件不存在、对象不存在、命令参数无效或对象格式错误时，向 stderr 报错并以非 0 退出。

运行公开测试：`python -B -m unittest discover -s tests -v`。

来源：CodeCrafters [`build-your-own-git`](https://github.com/codecrafters-io/build-your-own-git)，
原始 `starter_templates/python/code/app/main.py`，commit `c02c29b1214200af396347c112f1c3d4256c0bbb`。
`app/main.py` 保留了上游未完成代码；其余模块框架、题目说明与测试为 TraceLab 编写。上游代码采用 MIT 许可，见 `LICENSE`。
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
        "app/__init__.py": "",
        "app/cli.py": """\"\"\"命令分发。可以自由调整模块接口；保持 app/main.py 为进程入口。\"\"\"


def run(argv):
    # TODO: 解析 init / hash-object / cat-file / ls-tree / write-tree。
    raise NotImplementedError
""",
        "app/repository.py": """\"\"\"仓库目录、HEAD 与对象路径。\"\"\"


def init_repository(root):
    # TODO: 建立 .git/objects、.git/refs 和 .git/HEAD。
    raise NotImplementedError


def object_path(root, oid):
    # TODO: 返回该对象 ID 对应的松散对象路径。
    raise NotImplementedError
""",
        "app/objects.py": """\"\"\"Git 松散对象的编码、哈希、压缩、写入和读取。\"\"\"


def write_object(root, kind, payload):
    # TODO: 返回对象 ID，并把 zlib 压缩对象持久化。
    raise NotImplementedError


def read_object(root, oid):
    # TODO: 返回 (对象类型, 原始 payload)，校验对象头与长度。
    raise NotImplementedError
""",
        "app/trees.py": """\"\"\"解析 tree 对象，并把当前工作树递归写入对象库。\"\"\"


def tree_names(payload):
    # TODO: 解析 <mode> <name>\\0<20 bytes oid> 条目。
    raise NotImplementedError


def write_worktree(root):
    # TODO: 忽略 .git，递归保存 blob/tree，返回根 tree 的对象 ID。
    raise NotImplementedError
""",
        "tests/test_git_objects.py": """import hashlib
import os
import subprocess
import sys
import tempfile
import unittest
import zlib
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]


def run(cwd, *args):
    return subprocess.run([sys.executable, '-B', '-m', 'app.main', *args], cwd=cwd,
                          env={**os.environ, 'PYTHONPATH': str(PROJECT)},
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

    def test_write_tree_saves_nested_worktree(self):
        self.assertEqual(run(self.root, 'init').returncode, 0)
        (self.root / 'readme.txt').write_bytes(b'hello')
        (self.root / 'src').mkdir()
        (self.root / 'src' / 'main.py').write_bytes(b'print(1)\\n')
        result = run(self.root, 'write-tree')
        self.assertEqual(result.returncode, 0, result.stderr)
        oid = result.stdout.decode().strip()
        self.assertEqual(len(oid), 40)
        obj = self.root / '.git' / 'objects' / oid[:2] / oid[2:]
        raw = zlib.decompress(obj.read_bytes())
        self.assertTrue(raw.startswith(b'tree '))
        names = run(self.root, 'ls-tree', '--name-only', oid)
        self.assertEqual(names.returncode, 0, names.stderr)
        self.assertEqual(names.stdout.decode().splitlines(), ['readme.txt', 'src'])
        tree_payload = raw.split(b'\\0', 1)[1]
        pos = tree_payload.index(b'40000 src\\0') + len(b'40000 src\\0')
        child_oid = tree_payload[pos:pos + 20].hex()
        nested = run(self.root, 'ls-tree', '--name-only', child_oid)
        self.assertEqual(nested.returncode, 0, nested.stderr)
        self.assertEqual(nested.stdout.decode().splitlines(), ['main.py'])

    def test_object_module_round_trip(self):
        from app.repository import init_repository, object_path
        from app.objects import read_object, write_object
        init_repository(self.root)
        oid = write_object(self.root, 'blob', b'module bytes\\0')
        self.assertEqual(len(oid), 40)
        self.assertTrue(object_path(self.root, oid).is_file())
        self.assertEqual(read_object(self.root, oid), ('blob', b'module bytes\\0'))


if __name__ == '__main__':
    unittest.main()
""",
    },
    "editable": ["app/main.py", "app/cli.py", "app/repository.py", "app/objects.py", "app/trees.py"],
    "hidden_tests": """import hashlib
import os
import subprocess
import sys
import tempfile
import unittest
import zlib
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]


def run(cwd, *args):
    return subprocess.run([sys.executable, '-B', '-m', 'app.main', *args], cwd=cwd,
                          env={**os.environ, 'PYTHONPATH': str(PROJECT)},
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
        self.assertEqual(result.stdout.decode().splitlines(), ['lib', 'readme.txt'])

    def test_tree_module_parser(self):
        from app.trees import tree_names
        payload = b'100644 a.txt\\0' + bytes.fromhex('aa' * 20)
        payload += b'40000 lib\\0' + bytes.fromhex('bb' * 20)
        self.assertEqual(tree_names(payload), ['a.txt', 'lib'])

    def test_missing_object_fails(self):
        result = run(self.root, 'cat-file', '-p', 'a' * 40)
        self.assertNotEqual(result.returncode, 0)

    def test_invalid_command_fails(self):
        self.assertNotEqual(run(self.root, 'unknown').returncode, 0)

    def test_empty_worktree_is_valid_tree(self):
        result = run(self.root, 'write-tree')
        self.assertEqual(result.returncode, 0, result.stderr)
        oid = result.stdout.decode().strip()
        path = self.root / '.git' / 'objects' / oid[:2] / oid[2:]
        self.assertEqual(zlib.decompress(path.read_bytes()), b'tree 0\\0')

    def test_write_tree_is_stable_and_tracks_changes(self):
        (self.root / 'a.txt').write_bytes(b'first')
        first = run(self.root, 'write-tree')
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertEqual(run(self.root, 'write-tree').stdout, first.stdout)
        (self.root / 'a.txt').write_bytes(b'second')
        second = run(self.root, 'write-tree')
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertNotEqual(first.stdout, second.stdout)

    def test_write_tree_skips_git_directory(self):
        (self.root / '.git' / 'HEAD').write_text('changed')
        oid = run(self.root, 'write-tree').stdout.decode().strip()
        result = run(self.root, 'ls-tree', '--name-only', oid)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, b'')


if __name__ == '__main__':
    unittest.main()
""",
    "entry": {"file": "app/main.py", "function": "main"},
}
