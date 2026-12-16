from ._coursework import project

TASK = project(
    number=6,
    slug='rag-budget',
    title='RAG：在上下文预算内选择互斥证据',
    source='软件工程问答系统的检索与上下文组装',
    role='LLM 工程师',
    kind='algorithm',
    tags=['分组背包', '方案重建', '平局规则'],
    spec=('solve(groups,budget)。每组是同一来源的候选片段，片段为 '
     '[唯一小写字母串ID,正整数token成本,正整数价值]。每组至多取一个，允许跳组，总成本不超预算。最大化总价值，再最小化成本，最后选按组顺序组成的 ID 列表中字典序最小者。返回 '
     '[总价值,总成本,ID列表]。不重排组。最多 40 组、每组 8 个片段、预算 0 至 2000，不允许枚举所有组合。'),
    code=('def solve(groups,budget):\n'
     '    # TODO: 错误的按单片价值贪心\n'
     '    used=score=0\n'
     '    ids=[]\n'
     '    for group in groups:\n'
     '        for name,cost,gain in sorted(group,key=lambda x:-x[2]):\n'
     '            if used+cost<=budget:\n'
     '                used+=cost;score+=gain;ids.append(name);break\n'
     '    return [score,used,ids]\n'),
    public=[([[[['a', 3, 5], ['b', 1, 3]], [['c', 2, 4]]], 3], [7, 3, ['b', 'c']]),
     ([[[['z', 1, 1], ['a', 1, 1]]], 1], [1, 1, ['a']]), ([[], 0], [0, 0, []])],
    hidden=[([[[], [['x', 2, 3], ['b', 3, 3]], [['c', 1, 2], ['a', 2, 3]], [['f', 1, 2], ['k', 3, 4]]], 0],
      [0, 0, []]),
     ([[[], [['x', 2, 3], ['b', 3, 3]], [['c', 1, 2], ['a', 2, 3]], [['f', 1, 2], ['k', 3, 4]]], 1],
      [2, 1, ['c']]),
     ([[[], [['x', 2, 3], ['b', 3, 3]], [['c', 1, 2], ['a', 2, 3]], [['f', 1, 2], ['k', 3, 4]]], 3],
      [5, 3, ['a', 'f']]),
     ([[[], [['x', 2, 3], ['b', 3, 3]], [['c', 1, 2], ['a', 2, 3]], [['f', 1, 2], ['k', 3, 4]]], 4],
      [7, 4, ['x', 'c', 'f']]),
     ([[[], [['x', 2, 3], ['b', 3, 3]], [['c', 1, 2], ['a', 2, 3]], [['f', 1, 2], ['k', 3, 4]]], 6],
      [9, 6, ['x', 'c', 'k']]),
     ([[[], [['x', 2, 3], ['b', 3, 3]], [['c', 1, 2], ['a', 2, 3]], [['f', 1, 2], ['k', 3, 4]]], 10],
      [10, 7, ['x', 'a', 'k']])],
    runtime='python',
    extra="""
        groups = [[[chr(97+i)+suffix,1,2] for suffix in "dcba"] for i in range(24)]
        self.check(solve(groups,12),[24,12,[chr(97+i)+"a" for i in range(12)]])
""",
)
