"""以 CodeCrafters 官方 JavaScript starter 为原始框架的 HTTP 服务题。"""

from .codecrafters_license import LICENSE


TASK = {
    "id": "backend-http-file-server",
    "order": 51,
    "role": "后端工程师",
    "title": "从原始框架实现 HTTP/1.1 文件服务",
    "level": "中高级",
    "type": "feature",
    "tags": ["javascript", "node", "tcp", "http", "files"],
    "duration_minutes": 120,
    "description": (
        "基于 CodeCrafters 官方未完成的 JavaScript TCP starter，完成一个可用 HTTP 客户端"
        "实际访问的 HTTP/1.1 服务：路由、请求头、文件读取和上传、多个客户端。"
        "原始项目：https://github.com/codecrafters-io/build-your-own-http-server"
    ),
    "checklist": [
        "从原始 net.createServer 框架启动服务器，并支持 PORT 环境变量",
        "正确解析请求行、请求头和 Content-Length 指定的请求体",
        "实现 /、/echo/:text 和 /user-agent 路由",
        "实现 --directory 指定目录下的 GET/POST /files/:filename",
        "响应使用 CRLF、正确状态码、Content-Type 和字节级 Content-Length",
        "处理分片到达的请求和多个并发客户端，运行公开测试",
    ],
    "starter": {
        "README.md": """# HTTP/1.1 文件服务

从未完成的 `app/main.js` 开始，用 Node.js 标准库实现 TCP 上的 HTTP/1.1 服务。
运行命令为 `PORT=4221 node app/main.js --directory <目录>`（Windows PowerShell 可先设 `$env:PORT`）。
不设置 `PORT` 时使用 4221；监听 `127.0.0.1`。允许新增 `app/` 下的源码文件。

验收范围：

| 请求 | 结果 |
| --- | --- |
| `GET /` | 200，空响应体 |
| 未知路径 | 404，空响应体 |
| `GET /echo/<text>` | 200，`text/plain`，响应体为 URL 路径后缀 `<text>` 的 UTF-8 字节，不做百分号解码 |
| `GET /user-agent` | 200，`text/plain`，响应体为请求的 User-Agent 值 |
| `GET /files/<filename>` | 200，`application/octet-stream`，返回 `--directory` 目录中的原始文件字节；不存在则 404 |
| `POST /files/<filename>` | 201，把请求体原样保存到 `--directory` 目录中的文件 |

响应须使用 `\\r\\n` 分隔行，包含与实际响应体字节数一致的 `Content-Length`。
请求体长度按 `Content-Length` 的字节数计算；TCP 分片时要等完整请求体到达后再写文件。
测试请求会带 `Connection: close`，响应发送完成后应关闭该连接。不要求 keep-alive、压缩、目录遍历或大文件流式传输。
多个客户端应能同时获得响应，不能因某个连接等待更多字节而阻塞其他连接。

运行公开测试：`node --test`。测试通过真实 HTTP/TCP 连接验收服务，不依赖 CodeCrafters 的远程评测器。

来源：CodeCrafters [`build-your-own-http-server`](https://github.com/codecrafters-io/build-your-own-http-server)，
原始 `starter_templates/javascript/code/app/main.js` 和 `package.json`，commit `058db61117a978b52de170b0bb4a803f511325e3`。
`app/main.js` 保留了上游未完成代码；本题说明与测试为 TraceLab 编写。上游代码采用 MIT 许可，见 `LICENSE`。
""",
        "LICENSE": LICENSE,
        "package.json": """{
    "name": "@codecrafters/build-your-own-http-server",
    "version": "1.0.0",
    "description": "Build your own HTTP-Server challenge, from CodeCrafters",
    "main": "main.js",
    "scripts": {
        "dev": "node app/main.js"
    },
    "keywords": [
        "build-your-own-x"
    ],
    "author": "",
    "license": "MIT",
    "dependencies": {}
}
""".rstrip("\n"),
        "app/main.js": """const net = require("net");

// You can use print statements as follows for debugging, they'll be visible when running tests.
console.log("Logs from your program will appear here!");

// TODO: Uncomment the code below to pass the first stage
// const server = net.createServer((socket) => {
//   socket.on("close", () => {
//     socket.end();
//   });
// });
//
// server.listen(4221, "localhost");
""",
        "tests/helper.js": """const net = require('node:net');
const http = require('node:http');
const { spawn } = require('node:child_process');
const { setTimeout: delay } = require('node:timers/promises');

async function freePort() {
  return new Promise((resolve, reject) => {
    const server = net.createServer();
    server.once('error', reject);
    server.listen(0, '127.0.0.1', () => {
      const port = server.address().port;
      server.close(() => resolve(port));
    });
  });
}

async function startServer(directory) {
  const port = await freePort();
  const child = spawn(process.execPath, ['app/main.js', '--directory', directory], {
    cwd: process.cwd(), env: { ...process.env, PORT: String(port) },
    stdio: ['ignore', 'ignore', 'pipe'],
  });
  let errorOutput = '';
  child.stderr.on('data', chunk => { errorOutput += chunk.toString(); });
  for (let i = 0; i < 40; i++) {
    if (child.exitCode !== null) break;
    try {
      await new Promise((resolve, reject) => {
        const socket = net.connect(port, '127.0.0.1');
        socket.once('connect', () => { socket.destroy(); resolve(); });
        socket.once('error', reject);
      });
      return { port, async stop() {
        if (child.exitCode !== null) return;
        child.kill();
        await Promise.race([new Promise(resolve => child.once('exit', resolve)), delay(1000)]);
      } };
    } catch { await delay(50); }
  }
  child.kill();
  throw new Error('server did not listen on PORT: ' + errorOutput);
}

function request(port, method, url, body, headers = {}) {
  const payload = body == null ? null : Buffer.from(body);
  if (payload) headers = { ...headers, 'Content-Length': payload.length };
  return new Promise((resolve, reject) => {
    const req = http.request({ host: '127.0.0.1', port, method, path: url,
      headers: { Connection: 'close', ...headers }, agent: false }, res => {
      const chunks = [];
      res.on('data', chunk => chunks.push(chunk));
      res.on('end', () => resolve({ status: res.statusCode, headers: res.headers,
        body: Buffer.concat(chunks) }));
    });
    req.setTimeout(2000, () => req.destroy(new Error('request timeout')));
    req.once('error', reject);
    req.end(payload);
  });
}

function rawRequest(port, chunks) {
  return new Promise((resolve, reject) => {
    const socket = net.connect(port, '127.0.0.1');
    const received = [];
    socket.setTimeout(2000, () => socket.destroy(new Error('request timeout')));
    socket.once('error', reject);
    socket.on('data', chunk => received.push(chunk));
    socket.once('end', () => resolve(Buffer.concat(received)));
    socket.once('connect', async () => {
      for (const chunk of chunks) {
        socket.write(chunk);
        await delay(30);
      }
    });
  });
}

module.exports = { startServer, request, rawRequest };
""",
        "tests/http.test.js": """const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const os = require('node:os');
const path = require('node:path');
const { startServer, request } = require('./helper');

let directory, server;
test.before(async () => {
  directory = await fs.mkdtemp(path.join(os.tmpdir(), 'http-exam-'));
  server = await startServer(directory);
});
test.after(async () => {
  if (server) await server.stop();
  if (directory) await fs.rm(directory, { recursive: true, force: true });
});

test('root and missing routes return expected status', async () => {
  const root = await request(server.port, 'GET', '/');
  assert.equal(root.status, 200);
  assert.equal(root.body.length, 0);
  const missing = await request(server.port, 'GET', '/missing');
  assert.equal(missing.status, 404);
});

test('echo body and length', async () => {
  const response = await request(server.port, 'GET', '/echo/hello');
  assert.equal(response.status, 200);
  assert.equal(response.headers['content-type'], 'text/plain');
  assert.equal(response.body.toString(), 'hello');
  assert.equal(response.headers['content-length'], '5');
});

test('user-agent header', async () => {
  const response = await request(server.port, 'GET', '/user-agent', null,
    { 'User-Agent': 'TraceLab-test/1.0' });
  assert.equal(response.status, 200);
  assert.equal(response.body.toString(), 'TraceLab-test/1.0');
});

test('upload and download file bytes', async () => {
  const payload = Buffer.from([0, 1, 255, 10]);
  const uploaded = await request(server.port, 'POST', '/files/data.bin', payload);
  assert.equal(uploaded.status, 201);
  assert.deepEqual(await fs.readFile(path.join(directory, 'data.bin')), payload);
  const downloaded = await request(server.port, 'GET', '/files/data.bin');
  assert.equal(downloaded.status, 200);
  assert.equal(downloaded.headers['content-type'], 'application/octet-stream');
  assert.equal(downloaded.headers['content-length'], '4');
  assert.deepEqual(downloaded.body, payload);
});

test('responds to concurrent clients', async () => {
  const results = await Promise.all(Array.from({ length: 5 }, (_, i) =>
    request(server.port, 'GET', '/echo/' + i)));
  assert.deepEqual(results.map(r => r.body.toString()), ['0', '1', '2', '3', '4']);
});
""",
    },
    "editable": ["app/main.js"],
    "hidden_tests": """const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const os = require('node:os');
const path = require('node:path');
const { startServer, request, rawRequest } = require('./helper');

let directory, server;
test.before(async () => {
  directory = await fs.mkdtemp(path.join(os.tmpdir(), 'http-hidden-'));
  server = await startServer(directory);
});
test.after(async () => {
  if (server) await server.stop();
  if (directory) await fs.rm(directory, { recursive: true, force: true });
});

test('missing file is 404', async () => {
  const response = await request(server.port, 'GET', '/files/absent.bin');
  assert.equal(response.status, 404);
});

test('percent-encoded echo suffix stays literal', async () => {
  const response = await request(server.port, 'GET', '/echo/%E4%B8%AD');
  assert.equal(response.status, 200);
  assert.equal(response.body.toString(), '%E4%B8%AD');
  assert.equal(response.headers['content-length'], String(response.body.length));
});

test('waits for fragmented POST body', async () => {
  const body = Buffer.from([65, 0, 66, 255]);
  const head = Buffer.from('POST /files/split.bin HTTP/1.1\\r\\nHost: localhost\\r\\nContent-Length: 4\\r\\nConnection: close\\r\\n\\r\\n');
  const response = await rawRequest(server.port, [head, body.subarray(0, 2), body.subarray(2)]);
  assert.match(response.toString('latin1'), /^HTTP\\/1\\.1 201/);
  assert.deepEqual(await fs.readFile(path.join(directory, 'split.bin')), body);
});
""",
    "entry": {"file": "app/main.js", "function": "startServer"},
    "runtime": "node",
    "image": "node:22-slim",
    "hidden_test_path": "tests/hidden.test.js",
    "test_command": ["node", "--test"],
}
