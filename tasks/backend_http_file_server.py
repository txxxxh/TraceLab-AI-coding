"""以 CodeCrafters 官方 JavaScript starter 为原始框架的 HTTP 服务题。"""

from .codecrafters_license import LICENSE


TASK = {
    "id": "backend-http-file-server",
    "order": 51,
    "role": "后端工程师",
    "title": "实现多模块 HTTP/1.1 文件服务",
    "level": "中高级",
    "type": "feature",
    "tags": ["javascript", "node", "tcp", "http", "files"],
    "duration_minutes": 180,
    "description": (
        "基于 CodeCrafters 官方未完成的 JavaScript TCP starter，完成一个可用 HTTP 客户端"
        "实际访问的 HTTP/1.1 服务。可编辑入口、协议、路由与文件模块，完成"
        "请求分帧、路由、文件增删查、gzip 响应与持久连接。"
        "原始项目：https://github.com/codecrafters-io/build-your-own-http-server"
    ),
    "checklist": [
        "保留原始 net.createServer 入口，并接入可编辑的协议、路由和文件模块",
        "从 TCP 字节流正确拆分请求行、请求头和 Content-Length 请求体",
        "实现 /、/echo/:text 和 /user-agent 路由",
        "实现 --directory 指定目录下的 GET/POST/DELETE /files/:filename",
        "为支持 gzip 的客户端压缩 echo 响应",
        "支持同一连接上的连续或流水线请求及 Connection: close",
        "响应使用 CRLF、正确状态码、Content-Type 和字节级 Content-Length",
        "处理分片请求、二进制文件和多个并发客户端，运行公开测试",
    ],
    "starter": {
        "README.md": """# HTTP/1.1 文件服务

从未完成的 `app/main.js` 开始，用 Node.js 标准库实现 TCP 上的 HTTP/1.1 服务。
`app/protocol.js`、`routes.js`、`files.js` 是可修改的模块框架；全部 `app/` 源码可编辑。
模块导出函数也属于验收接口：`parseRequest(buffer)` 未收齐时返回 `null`，
收齐时返回 `{ request, consumed }`，其中 request 含 `method`、`path`、
小写键名的 `headers` 和原始 `Buffer body`；`consumed` 是已消耗的字节数。
`serializeResponse({ status, headers, body })` 返回完整 HTTP 响应 `Buffer`。
`routeRequest(request, directory)` 返回 `{ status, headers, body }`，其中 body 为 `Buffer`。
`files.js` 的 `readFile(directory, filename)` 返回文件 `Buffer`，
`writeFile(directory, filename, bytes)` 与 `deleteFile(directory, filename)` 完成相应操作。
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
| `DELETE /files/<filename>` | 204，删除已有文件；文件不存在则 404 |

响应须使用 `\\r\\n` 分隔行，包含与实际响应体字节数一致的 `Content-Length`。
请求体长度按 `Content-Length` 的字节数计算；TCP 分片时要等完整请求体到达后再写文件。
`GET /echo/<text>` 遇到 `Accept-Encoding` 包含 `gzip` 时，响应体须为 gzip 压缩后的字节，
带 `Content-Encoding: gzip`，`Content-Length` 为压缩后的字节数。
默认按 HTTP/1.1 保持连接；`Connection: close` 时，在完成当前响应后关闭连接。
同一连接上的连续请求和一次发送的流水线请求都应按顺序返回完整响应。
不要求目录遍历、其他压缩格式或大文件流式传输。
多个客户端应能同时获得响应，不能因某个连接等待更多字节而阻塞其他连接。

运行公开测试：`node --test`。测试通过真实 HTTP/TCP 连接验收服务，不依赖 CodeCrafters 的远程评测器。

来源：CodeCrafters [`build-your-own-http-server`](https://github.com/codecrafters-io/build-your-own-http-server)，
原始 `starter_templates/javascript/code/app/main.js` 和 `package.json`，commit `058db61117a978b52de170b0bb4a803f511325e3`。
`app/main.js` 保留了上游未完成代码；其余模块框架、题目说明与测试为 TraceLab 编写。上游代码采用 MIT 许可，见 `LICENSE`。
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
        "app/protocol.js": """// TCP 字节流中的 HTTP 请求分帧和响应序列化。
// 可以调整接口，但必须正确处理半个请求和多个连续请求。
function parseRequest(buffer) {
  // TODO: 未收齐时返回 null；收齐时返回请求与消耗的字节数。
  throw new Error('Not implemented');
}

function serializeResponse(response) {
  // TODO: 生成状态行、CRLF 头部和原始字节响应体。
  throw new Error('Not implemented');
}

module.exports = { parseRequest, serializeResponse };
""",
        "app/routes.js": """// 根据 method、path 和 headers 分发请求。
async function routeRequest(request, directory) {
  // TODO: /、/echo/、/user-agent、/files/ 路由与 gzip。
  throw new Error('Not implemented');
}

module.exports = { routeRequest };
""",
        "app/files.js": """// --directory 下的二进制文件读取、写入与删除。
async function readFile(directory, filename) {
  throw new Error('Not implemented');
}

async function writeFile(directory, filename, bytes) {
  throw new Error('Not implemented');
}

async function deleteFile(directory, filename) {
  throw new Error('Not implemented');
}

module.exports = { readFile, writeFile, deleteFile };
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
const zlib = require('node:zlib');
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

test('gzip echo is a valid compressed HTTP response', async () => {
  const response = await request(server.port, 'GET', '/echo/compress-me', null,
    { 'Accept-Encoding': 'gzip' });
  assert.equal(response.status, 200);
  assert.equal(response.headers['content-encoding'], 'gzip');
  assert.equal(response.headers['content-length'], String(response.body.length));
  assert.equal(zlib.gunzipSync(response.body).toString(), 'compress-me');
});
""",
        "tests/modules.test.js": """const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const os = require('node:os');
const path = require('node:path');
const { parseRequest, serializeResponse } = require('../app/protocol');
const { routeRequest } = require('../app/routes');
const files = require('../app/files');

test('protocol module waits for a full request and reports consumed bytes', () => {
  const first = Buffer.from('POST /files/a HTTP/1.1\\r\\nHost: local\\r\\nContent-Length: 3\\r\\n\\r\\nabc');
  const second = Buffer.from('GET / HTTP/1.1\\r\\nHost: local\\r\\n\\r\\n');
  assert.equal(parseRequest(first.subarray(0, first.length - 1)), null);
  const parsed = parseRequest(Buffer.concat([first, second]));
  assert.equal(parsed.consumed, first.length);
  assert.equal(parsed.request.method, 'POST');
  assert.equal(parsed.request.path, '/files/a');
  assert.equal(parsed.request.headers.host, 'local');
  assert.deepEqual(parsed.request.body, Buffer.from('abc'));
  assert.equal(parseRequest(second).request.method, 'GET');
});

test('response serializer preserves binary bytes and CRLF framing', () => {
  const bytes = serializeResponse({ status: 200,
    headers: { 'Content-Type': 'application/octet-stream' },
    body: Buffer.from([0, 255]) });
  assert.ok(Buffer.isBuffer(bytes));
  const headerEnd = bytes.indexOf(Buffer.from('\\r\\n\\r\\n'));
  assert.ok(headerEnd > 0);
  assert.match(bytes.subarray(0, headerEnd).toString(), /^HTTP\\/1\\.1 200/);
  assert.deepEqual(bytes.subarray(headerEnd + 4), Buffer.from([0, 255]));
});

test('file module writes, reads and removes binary content', async () => {
  const directory = await fs.mkdtemp(path.join(os.tmpdir(), 'http-modules-'));
  try {
    const payload = Buffer.from([0, 128, 255]);
    await files.writeFile(directory, 'data.bin', payload);
    assert.deepEqual(await files.readFile(directory, 'data.bin'), payload);
    await files.deleteFile(directory, 'data.bin');
    await assert.rejects(fs.readFile(path.join(directory, 'data.bin')));
  } finally {
    await fs.rm(directory, { recursive: true, force: true });
  }
});

test('route module produces a response for echo', async () => {
  const response = await routeRequest({ method: 'GET', path: '/echo/module',
    headers: {}, body: Buffer.alloc(0) }, os.tmpdir());
  assert.equal(response.status, 200);
  assert.ok(Buffer.isBuffer(response.body));
  assert.equal(response.body.toString(), 'module');
});
""",
    },
    "editable": ["app/main.js", "app/protocol.js", "app/routes.js", "app/files.js"],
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

test('DELETE removes an uploaded file', async () => {
  await fs.writeFile(path.join(directory, 'remove.bin'), Buffer.from('bye'));
  const deleted = await request(server.port, 'DELETE', '/files/remove.bin');
  assert.equal(deleted.status, 204);
  assert.equal(deleted.body.length, 0);
  const after = await request(server.port, 'GET', '/files/remove.bin');
  assert.equal(after.status, 404);
});

test('pipeline returns two ordered responses on one connection', async () => {
  const bytes = Buffer.from('GET /echo/one HTTP/1.1\\r\\nHost: localhost\\r\\nConnection: keep-alive\\r\\n\\r\\n' +
    'GET /echo/two HTTP/1.1\\r\\nHost: localhost\\r\\nConnection: close\\r\\n\\r\\n');
  const response = (await rawRequest(server.port, [bytes])).toString('latin1');
  assert.equal((response.match(/HTTP\\/1\\.1 200/g) || []).length, 2);
  assert.ok(response.indexOf('one') < response.indexOf('two'));
});
""",
    "entry": {"file": "app/main.js", "function": "startServer"},
    "runtime": "node",
    "image": "node:22-slim",
    "hidden_test_path": "tests/hidden.test.js",
    "test_command": ["node", "--test"],
}
