"""工程题把已有仓库的生产模块作为边界，离线评测独立检查每个边界。"""

import json
from functools import lru_cache
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1] / "courseware"


@lru_cache(None)
def snapshot(name):
    with ZipFile(ROOT / (name + ".zip")) as z:
        files = {k: z.read(k).decode() for k in z.namelist() if k.startswith("repo/")}
        assets = json.loads(z.read("assets.json"))
    for path, (_, size) in assets.items():
        files[path] = f"只读项目资源 · {size:,} 字节。可在终端按原路径读取。"
    return files, assets


# Project, producer, consumer, contract, component examples.
PY = {
    "acoustic-train": (
        "acoustic",
        "resnet.py",
        "ensemble.py",
        "batch_step(X,y,w,lr,reg) 返回一轮同步更新后的新参数，不能原地改 w。训练器使用该更新函数，负责验证、耐心计数和回滚。",
        "X,y,w,lr,reg",
        "return [a-lr*reg*a for a in w]",
        [
            ([[[1], [-1]], [1, 0], [0.0, 0.0], 1.0, 0.0], [0.5, 0.0]),
            ([[[0]], [1], [2.0, 0.0], 0.2, 0.5], [1.8, 0.1]),
        ],
    ),
    "acoustic-fft": (
        "acoustic",
        "resnet.py",
        "ensemble.py",
        "window_frames(signal,n,hop) 返回按时间排列、补零并乘周期窗后的二维实数数组。频谱模块接收这些帧，对每帧做快速变换。",
        "signal,n,hop",
        "return [signal[i:i+n] for i in range(0,len(signal)-n+1,hop)]",
        [
            ([[1, 2, 3, 4], 4, 3], [[0.0, 1.0, 3.0, 2.0], [0.0, 0.0, 0.0, 0.0]]),
            ([[3, 2, 1], 2, 1], [[0.0, 2.0], [0.0, 1.0], [0.0, 0.0]]),
        ],
    ),
    "ddpg-rebalance": (
        "trading",
        "models/actor.py",
        "environment.py",
        "project_weights(action,cap) 输出满足上限与总和约束的最近欧氏点。环境对每个动作调用此函数，再计算漂移、交易成本和回撤。",
        "action,cap",
        "return [min(cap,max(0,x)) for x in action]",
        [([[2, 0, 0], 0.6], [0.6, 0.2, 0.2]), ([[-1, -1, 0], 0.5], [0.25, 0.25, 0.5])],
    ),
    "ddpg-target": (
        "trading",
        "training/replay_buffer.py",
        "training/ddpg_trainer.py",
        "horizons(rows,n) 在 O(N) 内给每个起点输出 [有效长度,是否以真实终止结束(整数0或1)]。训练器利用该表计算回报，不得复制所有窗口。",
        "rows,n",
        "return [[min(n,len(rows)-i),int(row[1])] for i,row in enumerate(rows)]",
        [
            ([[[1, 0, 0], [2, 1, 0], [1, 0, 0]], 3], [[2, 1], [1, 1], [1, 0]]),
            ([[[0, 1, 2], [0, 0, 0]], 2], [[1, 1], [1, 0]]),
        ],
    ),
    "rag-fusion": (
        "retrieval",
        "data_processor.py",
        "prompt_router.py",
        "normalize_hits(rankings) 返回各路分别按首见顺序去重的二维列表。路由器接收去重结果，做融合，保留零权重来源。",
        "rankings",
        "return [sorted(set(group)) for group in rankings]",
        [([[["z", "a", "z"], ["z"]]], [["z", "a"], ["z"]]), ([[[], ["q", "p", "q"]]], [[], ["q", "p"]])],
    ),
    "rag-budget": (
        "retrieval",
        "data_processor.py",
        "prompt_builder.py",
        "prune_groups(groups,budget) 删除超过总预算的候选。每组内相同成本只保留价值最高者，同分保留 ID 最小者。组内按成本升序，保留空组和原组序。组装器基于该结果做全局优化。",
        "groups,budget",
        "return [[x for x in g if x[1]<=budget] for g in groups]",
        [
            ([[[["b", 2, 4], ["a", 2, 4], ["c", 1, 2]], []], 2], [[["c", 1, 2], ["a", 2, 4]], []]),
            ([[[["x", 1, 2], ["y", 1, 3], ["z", 2, 4]]], 1], [[["y", 1, 3]]]),
        ],
    ),
    "circuit": (
        "campus",
        "src/subjects/circuit_config.py",
        "src/solvers/circuit_solver.py",
        "conductances(edges) 去掉自环，将无向并联支路合并为 [较小节点,较大节点,总电导] 行，按端点字典序升序。求解器根据电导网络和两端点计算阻值。",
        "edges",
        "return [[a,b,1/r] for a,b,r in edges]",
        [
            ([[[2, 1, 4], [1, 2, 4], [1, 1, 1]]], [[1, 2, 0.5]]),
            ([[[4, 1, 2], [3, 0, 4]]], [[0, 3, 0.25], [1, 4, 0.5]]),
        ],
    ),
    "agent-vote": (
        "campus",
        "src/retriever.py",
        "src/agent_core.py",
        "source_votes(records) 解析并按来源限票，按各来源第一次有效记录的顺序返回 [来源,既约分子,正分母,权重] 行。决策层再按分数值合并，禁止使用浮点分组。",
        "records",
        "return [[s,int(float(x)),1,w] for s,x,w in records if x.isdigit()]",
        [
            ([[["a", "1/2", 3], ["a", "1", 2]]], [["a", 1, 2, 3]]),
            ([[["b", "bad", 5], ["a", "-.5", 2], ["b", "2", 1]]], [["a", -1, 2, 2], ["b", 2, 1, 1]]),
        ],
    ),
}

# Only the standard-library exam functions are loaded. Legacy training, UI and
# remote clients must not be initialized by the grading process.
LOADER = """import ast
from pathlib import Path

def component(path, name):
    tree = ast.parse(Path(path).read_text(encoding="utf-8"), path)
    tree.body = [item for item in tree.body if isinstance(item, ast.FunctionDef)
                 and (item.name == name or item.name.startswith("exam_"))]
    scope = {}
    exec(compile(tree, path, "exec"), scope)
    return scope[name]
"""


def python_project(slug, signature, public, hidden, extra, build):
    project, left, right, contract, args, bug, checks = PY[slug]
    left, right = "repo/" + left, "repo/" + right
    files, assets = snapshot(project)
    files = dict(files)
    func = contract.split("(")[0]
    profiles = {
        "acoustic-train": (
            "batch_step",
            "X,y,V,z,lr,reg,epochs,patience,step",
            "return [0,[0.]*(len(X[0])+1),0.,0]",
        ),
        "acoustic-fft": ("window_frames(signal,n,hop)", "frames", "return frames"),
        "ddpg-rebalance": (
            "[project_weights(a,cap) for a in actions],returns,fee",
            "weights,returns,fee",
            "return [[[w,1.] for w in weights],0.]",
        ),
        "ddpg-target": (
            "rows,horizons(rows,n),gamma",
            "rows,limits,gamma",
            "return [[m,rows[i][0]] for i,(m,end) in enumerate(limits)]",
        ),
        "rag-fusion": (
            "normalize_hits(rankings),weights,k,limit",
            "rankings,weights,k,limit",
            "return list(dict.fromkeys(x for g in rankings for x in g))[:limit]",
        ),
        "rag-budget": ("prune_groups(groups,budget),budget", "groups,budget", "return [0,0,[]]"),
        "circuit": ("conductances(edges),a,b", "network,a,b", "return -1."),
        "agent-vote": ("source_votes(records)", "votes", "return []"),
    }
    call, params, start = profiles[slug]
    if slug == "acoustic-train":
        call = signature + ",batch_step"
    files[left] += f"\n\n# 离线项目接口：{contract}\ndef {func}({args}):\n    {bug}\n"
    files[right] += f"\n\n# TODO: 接入上游数据，完成项目验收流程\ndef exam_pipeline({params}):\n    {start}\n"
    files["app/__init__.py"] = ""
    files["app/pipeline.py"] = (
        LOADER
        + f"""
{func} = component({left!r}, {func!r})
execute = component({right!r}, "exam_pipeline")


def solve({signature}):
    return execute({call})
"""
    )

    def suite(rows, index, scale=""):
        inputs, expected = checks[index]
        return (
            build(rows, scale, func)
            + f"""
    def test_component(self):
        self.check({func}(*{inputs!r}), {expected!r})
"""
        )

    files["tests/test_public.py"] = suite(public, 0)
    note = (
        contract
        + " 执行链见 app/pipeline.py。离线运行器只从两个生产模块提取接口函数及 exam_ 前缀的顶层辅助函数。标准库依赖请在函数内导入。原工程深度学习和联网流程不启动。"
    )
    return (
        files,
        assets,
        [right, left],
        note,
        suite(hidden, 1, extra),
        dict(runtime="python"),
        "exam_pipeline",
    )


JS = {
    "seat-plan": (
        "cinema",
        "layout/freeRuns.js",
        "freeRuns",
        "rows",
        "返回按行号、起点升序的所有极大空段 [行号,左端,右开端]。主程序据此选座。",
        "rows,k",
        "return freeRuns(rows)[0]?.slice(0,2) ?? [];",
        [([["..#.|"]], [[0, 0, 2], [0, 3, 4]]), ([["#..", ".|."]], [[0, 1, 3], [1, 0, 1], [1, 2, 3]])],
    ),
    "seat-holds": (
        "theater",
        "booking/transition.js",
        "transition",
        "seat,t,op,user,ttl",
        "输入单座状态、当前时刻、操作、用户和时限。先按时刻判断是否过期，再返回成功后的新状态，失败返回 null。主程序维护到期索引和整单原子性。",
        "n,ttl,events",
        "const seats=Array(n).fill(['',0]);\n  return [events.map(()=>0),seats];",
        [([["a", 3], 3, "hold", "b", 2], ["b", 5]), ([["a", -1], 5, "refund", "a", 1], ["", 0])],
    ),
    "cinema-ledger": (
        "cinema",
        "billing/allocation.js",
        "allocate",
        "prices,discount",
        "返回按原票顺序分摊后的实付列表。主程序基于该列表逐单校验和退款。",
        "prices,discount,groups",
        "return [allocate(prices,discount),[],0];",
        [([[1, 1, 1], 2], [0, 0, 1]), ([[1, 2, 3], 3], [0, 1, 2])],
    ),
}


def node_project(slug, public, hidden, extra, build):
    project, module, func, args, contract, signature, stub, checks = JS[slug]
    files, assets = snapshot(project)
    files = dict(files)
    main, helper = "repo/main.js", "repo/" + module
    files[
        helper
    ] = f"""// TODO: {contract}
function {func}({args}) {{
  return [];
}}
if (typeof module !== 'undefined') module.exports = {func};
"""
    files[main] = files[main].replace(
        "document.addEventListener('DOMContentLoaded'",
        "if (typeof document !== 'undefined') document.addEventListener('DOMContentLoaded'",
    )
    files[
        main
    ] += f"""
// 离线订单回放也使用 TheaterApp，浏览器和 Node 共享领域逻辑。
function replay({signature}) {{
  const {func} = typeof require === 'function' ? require('./{module}') : globalThis.{func};
  {stub}
}}
TheaterApp.replay = replay;
if (typeof module !== 'undefined') module.exports = TheaterApp;
"""
    files["repo/index.html"] = files["repo/index.html"].replace(
        "</head>", f'<script src="{module}"></script>\n</head>'
    )
    files["tests/package.json"] = '{"type":"module"}'

    def suite(rows, i, scale=""):
        params, expected = checks[i]
        return build(
            rows,
            scale,
            f"""
import TheaterApp from '../repo/main.js';
import {func} from '../repo/{module}';
const solve = TheaterApp.replay;
test('domain contract', () => assert.deepEqual({func}(...{json.dumps(params)}), {json.dumps(expected)}));""",
        )

    files["tests/public.test.js"] = suite(public, 0)
    note = f"{func}({args}) {contract} 在 main.js 的 TheaterApp.replay 实现完整回放，保留浏览器入口和现有模块导出。原项目的 Jest 测试仅供阅读，验收用 node --test tests/public.test.js。"
    options = dict(
        runtime="node",
        image="node:22-slim",
        test_command=["node", "--test", "tests/public.test.js"],
        hidden_test_path="tests/hidden.test.js",
    )
    return (
        files,
        assets,
        [main, helper, "repo/index.html", "repo/main.css"],
        note,
        suite(hidden, 1, extra),
        options,
        "replay",
    )


DB = "TDB-main/src/server/storage_engine/"
NATIVE = {
    "platform": (
        "platform",
        "platform.cpp",
        "player.cpp",
        "visible 判断单次穿越，输入为平台行拼接轨迹行共 10 个元素，返回整数 1 或 0。player 的 solve 负责最早时刻与平局。",
        "visible",
        [([0, 1, 0, 3, 2, 1, 0, 0, 4, 4], 1), ([0, 3, 0, 2, 1, 1, 0, 0, 4, 2], 0)],
    ),
    "range-index": (
        "database",
        DB + "index/bplus_tree.cpp",
        DB + "index/bplus_tree_index.cpp",
        "rank_bucket 接收单条操作，返回该操作涉及的键值坐标数。插入或删除返回 1，闭区间返回含端点的整数个数（反向为 0），排名查询返回 0。索引层实现动态聚合。",
        "rank_bucket",
        [([3, -2, 3], 6), ([3, 8, 2], 0)],
    ),
    "buffer-pool": (
        "database",
        DB + "buffer/frame_manager.cpp",
        DB + "buffer/buffer_pool.cpp",
        "C++ 回放约定：首行 [capacity]，后续行 [操作码,页号]，get=1、put=2、dirty=3。update_pin 输入 [当前引用数,操作码]，返回新引用数，无效操作返回 -1。池层负责淘汰和日志。",
        "update_pin",
        [([0, 2], -1), ([2, 3], 2)],
    ),
    "mvcc": (
        "database",
        DB + "recorder/record_manager.cpp",
        DB + "transaction/mvcc_trx.cpp",
        "C++ 回放约定：每行操作字符换成 ASCII 整数，其他三列不变。输出每个数单独一行 [值]。visible_version 输入 [快照时刻,升序的提交时刻...]，返回严格早于快照的最后一个提交时刻，无则 -1，要求二分。事务模块负责读写集和冲突判定。",
        "visible_version",
        [([5, 1, 3, 5, 6], 3), ([1, 1, 2], -1)],
    ),
    "timed-path": (
        "platform",
        "platform.cpp",
        "ai.cpp",
        "C++ 回放约定：首行 [period]，后续每格为原字符 ASCII 整数。返回 [[最少秒数]]。can_land 输入 [字符编码,到达时间,周期]，返回 0 或 1。AI 模块负责路径搜索。",
        "can_land",
        [([ord("1"), 3, 2], 1), ([ord("0"), 3, 2], 0)],
    ),
}

SCALE = {
    "buffer-pool": """
    Rows input{{12000}}, expected;
    for(int i=0;i<12000;i++){input.push_back({1,i});expected.push_back({2,-1,0});}
    for(int i=11999;i>=0;i--){input.push_back({2,i});expected.push_back({0,-1,0});}
    for(int i=0;i<12000;i++){input.push_back({1,12000+i});expected.push_back({2,i,0});}
    if(solve(input)==expected) ++passed;
""",
    "mvcc": """
    Rows input{{'B',0,0,0}}, expected;
    for(int i=1;i<=12000;i++){
        input.insert(input.end(),{{'B',i,0,0},{'W',i,0,i},{'C',i,0,0},{'G',0,0,0}});
        expected.insert(expected.end(),{{1},{-1}});
    }
    if(solve(input)==expected) ++passed;
""",
    "timed-path": """
    Rows input(80,std::vector<int>(80,'.'));
    input.insert(input.begin(),std::vector<int>{10});
    if(solve(input)==Rows{{157}}) ++passed;
""",
}


def native_project(slug, public, hidden, extra, build):
    project, left, right, contract, func, checks = NATIVE[slug]
    files, assets = snapshot(project)
    files = dict(files)
    left, right = "repo/" + left, "repo/" + right
    files[
        "repo/replay.h"
    ] = f"""#pragma once
#include <vector>
using Rows = std::vector<std::vector<int>>;
int {func}(const std::vector<int>& data);
Rows solve(const Rows& rows);
"""
    for path, stub in [
        (left, f"int {func}(const std::vector<int>& data) {{ return data.empty() ? -1 : 0; }}"),
        (
            right,
            "Rows solve(const Rows& rows) {\n    // TODO: 接入领域模块并回放全部事件\n    return rows;\n}",
        ),
    ]:
        files[path] = (
            '#ifdef EXAM_REPLAY\n#include "replay.h"\n' + stub + "\n#else\n" + files[path] + "\n#endif\n"
        )

    def convert(args, expected):
        if slug == "buffer-pool":
            return [
                [[[args[0]]] + [[{"get": 1, "put": 2, "dirty": 3}[op], p] for op, p in args[1]]],
                expected,
            ]
        if slug == "mvcc":
            return [[[[ord(op), *rest] for op, *rest in args[0]]], [[n] for n in expected]]
        if slug == "timed-path":
            return [[[[args[1]]] + [list(map(ord, row)) for row in args[0]]], [[expected]]]
        return args, expected

    def suite(rows, index, scale=""):
        case, value = checks[index]
        converted = [convert(*row) for row in rows]
        literal = json.dumps(case).replace("[", "{").replace("]", "}")
        return build(converted, scale, func, f"{func}({literal}) == {value}")

    files["tests/public.cpp"] = suite(public, 0)

    def command(name):
        return [
            "sh",
            "-c",
            f"g++ -std=c++20 -O2 -Wall -Wextra -Werror -pedantic -DEXAM_REPLAY -Irepo {left} {right} tests/{name}.cpp -o /tmp/check && /tmp/check",
        ]

    options = dict(
        runtime="cpp",
        image="tracelab-gcc-runner:14-v1",
        test_command=command("public"),
        hidden_test_command=command("hidden"),
        hidden_test_path="tests/hidden.cpp",
        test_count_per_suite=len(public) + 1,
    )
    note = (
        contract
        + " 验收使用 repo/replay.h 和 EXAM_REPLAY 条件编译分支，保留原始 GUI 或数据库构建。下方样例为逻辑参数，实际编码请看 tests/public.cpp。"
    )
    return files, assets, [right, left], note, suite(hidden, 1, SCALE.get(slug, extra)), options, "solve"
