from ._coursework import project

TASK = project(
    number=5,
    slug='rag-fusion',
    title='RAG：合并多路检索并稳定截断',
    source='软件工程问答系统的检索与上下文组装',
    role='LLM 工程师',
    kind='bug-fix',
    tags=['去重排名', '加权融合', '稳定排序'],
    spec=('solve(rankings,weights,k,limit)。每路按相关度提供文档 ID 字符串列表。路内重复只保留第一次，压紧名次后从 1 开始计，每路贡献 '
     'weights[i]/(k+名次)。全部累加后按 Python round(score,10) 降序，同分按先遍历路、再遍历路内时首次出现的顺序。返回前 limit 个 ID。k、limit '
     '和整数权重非负，零权重路仍参与首见和候选。总命中数最多 20 万，要求避免反复线性查找。'),
    code=('def solve(rankings,weights,k,limit):\n'
     '    scores={}\n'
     '    for docs,w in zip(rankings,weights):\n'
     '        for pos,item in enumerate(docs,1):\n'
     '            scores[item]=scores.get(item,0)+w/(k+pos)\n'
     '    return sorted(scores,key=lambda x:(-scores[x],x))[:limit]\n'),
    public=[([[['b', 'b', 'a'], ['a', 'c']], [1, 1], 1, 2], ['a', 'b']),
     ([[['z', 'a'], ['b', 'a']], [0, 0], 0, 4], ['z', 'a', 'b']), ([[], [], 0, 1], [])],
    hidden=[([[['b', 'c', 'a', 'b', 'a', 'a', 'a'], ['a', 'b', 'c', 'a'], ['c', 'c', 'd', 'b'], []], [1, 1, 1, 1], 0,
       2],
      ['b', 'c']),
     ([[['b', 'c', 'a', 'b', 'a', 'a', 'a'], ['a', 'b', 'c', 'a'], ['c', 'c', 'd', 'b'], []], [0, 1, 5, 1], 20,
       4],
      ['c', 'b', 'd', 'a']),
     ([[['b', 'c', 'a', 'b', 'a', 'a', 'a'], ['a', 'b', 'c', 'a'], ['c', 'c', 'd', 'b'], []], [2, 1, 0, 1], 1,
       1],
      ['b']),
     ([[['b', 'c', 'a', 'b', 'a', 'a', 'a'], ['a', 'b', 'c', 'a'], ['c', 'c', 'd', 'b'], []], [1, 1, 1, 1],
       1000000, 3],
      ['b', 'c', 'a']),
     ([[['b', 'c', 'a', 'b', 'a', 'a', 'a'], ['a', 'b', 'c', 'a'], ['c', 'c', 'd', 'b'], []], [1, 3, 2, 1], 60,
       0],
      []),
     ([[['b', 'c', 'a', 'b', 'a', 'a', 'a'], ['a', 'b', 'c', 'a'], ['c', 'c', 'd', 'b'], []], [10, 1, 8, 1], 2,
       8],
      ['c', 'b', 'a', 'd'])],
    runtime='python',
    extra="""
        ids = [str(i) for i in range(30000)]
        self.check(solve([ids+ids,ids[::-1]],[1,1],0,4),["0","29999","1","29998"])
""",
)
