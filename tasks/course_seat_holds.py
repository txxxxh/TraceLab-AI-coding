from ._coursework import project

TASK = project(
    number=14,
    slug='seat-holds',
    title='影院预订：处理过期、抢座和原子支付',
    source='25 组电影院选座项目',
    role='前端工程师',
    kind='bug-fix',
    tags=['事件顺序', '超时回收', '原子性'],
    spec=('solve(n,ttl,events)。座位 0 至 n−1 初始空闲 ["",0]。时间非递减的事件 [t,op,user,座号列表] 在 t≥0 '
     '到达，同刻按输入顺序。先释放所有到期时间≤t的预订。hold 将空位锁定为 [user,t+ttl]，pay 把本人预订改为 [user,-1] 已售，cancel 取消本人预订，refund '
     '退本人已售票。user 非空，ttl 正，座号列表非空，越界、重复或任一状态不符整单失败，过期释放仍生效。返回 [逐事件成功标志列表(整数1/0),末次事件后所有座位状态]。最多 5 万座位、10 '
     '万个座号请求，避免每次全场扫描。'),
    code=('export function solve(n,ttl,events) {\n'
     '  const seats=Array(n).fill(["",0]);\n'
     '  const flags=[];\n'
     '  for (const [t,op,user,ids] of events) {\n'
     '    // BUG: 共享状态，部分写入，未处理到期\n'
     '    for (const id of ids) if (seats[id]) seats[id][0]=user;\n'
     '    flags.push(1);\n'
     '  }\n'
     '  return [flags,seats];\n'
     '}\n'),
    public=[([3, 3, [[0, 'hold', 'a', [0, 1]], [3, 'pay', 'a', [0]]]], [[1, 0], [['', 0], ['', 0], ['', 0]]]),
     ([3, 3, [[1, 'hold', 'a', [2]], [1, 'hold', 'b', [1, 2]], [2, 'pay', 'a', [2]]]],
      [[1, 0, 1], [['', 0], ['', 0], ['a', -1]]]),
     ([3, 3, []], [[], [['', 0], ['', 0], ['', 0]]])],
    hidden=[([3, 3, [[0, 'hold', 'a', [0, 0]], [1, 'hold', 'a', [3]], [2, 'hold', 'a', [0]]]],
      [[0, 0, 1], [['a', 5], ['', 0], ['', 0]]]),
     ([3, 3, [[0, 'hold', 'a', [0]], [1, 'cancel', 'a', [0]], [2, 'hold', 'b', [0]], [3, 'pay', 'b', [0]]]],
      [[1, 1, 1, 1], [['b', -1], ['', 0], ['', 0]]]),
     ([3, 3,
       [[1, 'hold', 'a', [1, 2]], [2, 'pay', 'a', [1, 2]], [4, 'refund', 'b', [1]],
        [5, 'refund', 'a', [1, 2]]]],
      [[1, 1, 0, 1], [['', 0], ['', 0], ['', 0]]]),
     ([3, 3, [[1, 'hold', 'a', [2]], [2, 'cancel', 'b', [2]], [3, 'hold', 'b', [2]], [4, 'hold', 'b', [2]]]],
      [[1, 0, 0, 1], [['', 0], ['', 0], ['b', 7]]]),
     ([3, 3,
       [[0, 'hold', 'a', [2]], [1, 'pay', 'a', [2]], [2, 'cancel', 'a', [2]], [3, 'refund', 'a', [2]],
        [3, 'hold', 'b', [2]]]],
      [[1, 1, 0, 1, 1], [['', 0], ['', 0], ['b', 6]]]),
     ([3, 3,
       [[0, 'hold', 'a', [0, 1]], [1, 'pay', 'a', [0]], [3, 'pay', 'a', [1]], [5, 'refund', 'a', [0, 1]]]],
      [[1, 1, 0, 0], [['a', -1], ['', 0], ['', 0]]])],
    runtime='node',
    extra="""
    const events = Array.from({length:20000},(_,i)=>[i,'hold','a',[i]]);
    const [flags,state] = solve(20000,1,events);
    assert.equal(flags.length,20000);
    assert.ok(flags.every(x=>x===1));
    assert.deepEqual(state[19999],['a',20000]);
    assert.ok(state.slice(0,-1).every(([u,e])=>u==='' && e===0));
""",
)
