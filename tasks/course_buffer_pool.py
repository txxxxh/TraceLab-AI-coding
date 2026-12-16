from ._coursework import project

TASK = project(
    number=9,
    slug='buffer-pool',
    title='缓冲池：带引用计数的脏页淘汰',
    source='TDB 数据库实验',
    role='后端工程师',
    kind='feature',
    tags=['固定页', '脏页回写', '有序索引'],
    spec=('solve(capacity,events)。初始空池，事件 [op,page]，页号非负。get 命中返回码 1 并加一次引用，缺页装入码 2、引用为 1、初始干净。满池只淘汰引用为 0 且最后一次成功 '
     'get 最早的页。put 减一次引用，dirty 标脏，二者仅在当前有引用时合法，成功码 0。非法或无可淘汰页码 -1，不改变状态。每个事件输出 '
     '[返回码,被淘汰页或-1,本次是否回写脏页(整数0/1)]。容量 1 到 50000，至多 20 万次操作，要求摊还 O(log 事件数) 或更优。'),
    code=('def solve(capacity, events):\n'
     '    pins = {}\n'
     '    log = []\n'
     '    for op,page in events:\n'
     '        # TODO: 缺少淘汰索引、写回和错误处理\n'
     '        pins[page] = pins.get(page,0) + (1 if op=="get" else -1)\n'
     '        log.append([0,-1,0])\n'
     '    return log\n'),
    public=[([1, [['get', 1], ['dirty', 1], ['put', 1], ['get', 2]]], [[2, -1, 0], [0, -1, 0], [0, -1, 0], [2, 1, 1]]),
     ([1, [['get', 1], ['get', 2], ['put', 1], ['get', 2]]], [[2, -1, 0], [-1, -1, 0], [0, -1, 0], [2, 1, 0]]),
     ([2, [['put', 1], ['dirty', 2]]], [[-1, -1, 0], [-1, -1, 0]])],
    hidden=[([2, [['get', 1], ['get', 2], ['put', 2], ['put', 1], ['get', 3]]],
      [[2, -1, 0], [2, -1, 0], [0, -1, 0], [0, -1, 0], [2, 1, 0]]),
     ([1, [['get', 0], ['get', 0], ['put', 0], ['get', 1], ['put', 0], ['get', 1]]],
      [[2, -1, 0], [1, -1, 0], [0, -1, 0], [-1, -1, 0], [0, -1, 0], [2, 0, 0]]),
     ([2, [['get', 1], ['put', 1], ['get', 2], ['put', 2], ['get', 1], ['put', 1], ['get', 3]]],
      [[2, -1, 0], [0, -1, 0], [2, -1, 0], [0, -1, 0], [1, -1, 0], [0, -1, 0], [2, 2, 0]]),
     ([1, [['get', 1], ['dirty', 1], ['put', 1], ['dirty', 1], ['get', 1], ['put', 1], ['get', 0]]],
      [[2, -1, 0], [0, -1, 0], [0, -1, 0], [-1, -1, 0], [1, -1, 0], [0, -1, 0], [2, 1, 1]]),
     ([3, []], []),
     ([2,
       [['get', 2], ['dirty', 2], ['put', 2], ['get', 1], ['put', 1], ['get', 2], ['get', 3], ['put', 2],
        ['get', 4]]],
      [[2, -1, 0], [0, -1, 0], [0, -1, 0], [2, -1, 0], [0, -1, 0], [1, -1, 0], [2, 1, 0], [0, -1, 0],
       [2, 2, 1]])],
    runtime='python',
    extra="""
        n = 12000
        events = [["get",i] for i in range(n)]+[["put",i] for i in reversed(range(n))]
        events += [["get",i+n] for i in range(n)]
        result = solve(n,events)
        self.assertEqual(len(result),3*n)
        self.assertTrue(all(row == [2,i,0] for i,row in enumerate(result[2*n:])))
""",
)
