from ._coursework import project

TASK = project(
    number=8,
    slug='agent-vote',
    title='答案解析：多求解器精确投票',
    source='未央城多学科答题 Agent',
    role='LLM 工程师',
    kind='bug-fix',
    tags=['有理数归一化', '来源限票', '冲突裁决'],
    spec=('solve(records)。每条 [来源字符串,答案字符串,正整数权重]。只接受 Python fractions.Fraction '
     '可以直接解析的字符串，解析失败或分母为零时忽略。每个来源只采用权重最大的一条有效记录，权重相同保留最早者。按精确有理数合并总权重。平局依次选绝对值较小、数值较小者。返回 '
     '[既约分子,正分母,合计权重]，无有效答案返回 []。最多 10 万条，数值可能超出双精度整数范围。'),
    code=('def solve(records):\n'
     '    # BUG: 目前按原字符串累计，来源可重复投票\n'
     '    scores={}\n'
     '    for src,raw,w in records:\n'
     '        scores[raw]=scores.get(raw,0)+w\n'
     '    return max(scores,key=scores.get) if scores else []\n'),
    public=[([[['A', '1/2', 3], ['B', '0.5', 4]]], [1, 2, 7]),
     ([[['a', 'bad', 7], ['a', '-2', 3], ['a', '2', 3]]], [-2, 1, 3]), ([[]], [])],
    hidden=[([[['x', '1/0', 1]]], []), ([[['a', '1', 1], ['a', '2', 2], ['a', 'NaN', 4]]], [2, 1, 2]),
     ([[['x', '-3/6', 5], ['b', '.5', 5]]], [-1, 2, 5]),
     ([[['x', '9007199254740993', 2], ['z', '9007199254740992', 2]]], [9007199254740992, 1, 2]),
     ([[['a', '1e-3', 1], ['b', '1/1000', 2]]], [1, 1000, 3]), ([[['a', '4', 2], ['b', '-2', 2]]], [-2, 1, 2])],
    runtime='python',
    extra="""
        records = [[str(i),str(i%2),1] for i in range(1000)]
        self.check(solve(records+records+[["extra","-0",1]]),[0,1,501])
""",
)
