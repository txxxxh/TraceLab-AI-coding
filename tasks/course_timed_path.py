from ._coursework import project

TASK = project(
    number=16,
    slug='timed-path',
    title='平台 AI：周期门与一次冲刺的最短路',
    source='OOP 平台游戏的运动与碰撞模块',
    role='后端工程师',
    kind='algorithm',
    tags=['时间取模', '多层状态', '最短路'],
    spec=('solve(grid,period)。非空等宽字符串网格，左上到右下，两端均为 .。时间 0 出发，每秒原地等待或向四邻走一步，整局额外允许一次以一秒沿某一方向移动两格，中间格可穿过。落点必须在界内，不能是 '
     '#；. 总可用，数字 d 只在到达时刻 t 满足 t % period == d 时可用，等待也检查。返回最少秒数或 -1。行列各至多 80，period 为 2 至 10。'),
    code=('from collections import deque\n'
     '\n'
     'def solve(grid,period):\n'
     '    queue=deque([(0,0,0)])\n'
     '    visited=set()\n'
     '    # TODO: 到达同一格不意味着状态等价\n'
     '    while queue:\n'
     '        i,j,t=queue.popleft()\n'
     '        if (i,j) in visited: continue\n'
     '        visited.add((i,j))\n'
     '    return -1\n'),
    public=[([['.#.'], 2], 1), ([['.##.'], 2], -1), ([['.'], 2], 0)],
    hidden=[([['.#0.'], 3], 4), ([['..#', '#1.', '##.'], 2], 5), ([['.#.#.'], 2], -1),
     ([['.20#', '.#1.', '...0', '###.'], 3], 6), ([['.####', '.####', '0....'], 4], 7), ([['.0000.'], 2], -1)],
    runtime='python',
    extra="""
        grid = ["."*80 for _ in range(80)]
        self.assertEqual(solve(grid,10),157)
""",
)
