from ._coursework import project

TASK = project(
    number=12,
    slug='platform',
    title='C++：修复高速移动时的穿台问题',
    source='OOP 平台游戏的运动与碰撞模块',
    role='后端工程师',
    kind='bug-fix',
    tags=['连续碰撞', '精确分数', '边界裁决'],
    spec=('solve(rows)。屏幕 y 向下。先给多条 [0,id,left,right,y] 表示水平单向平台，覆盖左闭右开的横向区间，id 唯一非负。随后每条 [1,x0,y0,x1,y1] '
     '为独立的一帧角色脚底点匀速轨迹。只从上向下接触算命中，时间 t 属于 (0,1]，取最早接触，同刻取最小 id。每次轨迹输出 [id,t既约分子,t正分母] 或 []。最多 500 平台、2000 '
     '条轨迹，坐标绝对值至多 10^8。避免整数溢出和浮点边界误判。'),
    code=('#include <vector>\n'
     'using Rows = std::vector<std::vector<int>>;\n'
     'Rows solve(const Rows& rows) {\n'
     '    Rows result;\n'
     '    for (const auto& p : rows) if (p[0]==1) {\n'
     '        result.emplace_back();\n'
     '        for (const auto& s : rows)\n'
     '            if (s[0]==0 && p[4]==s[4] && p[3]>=s[2] && p[3]<=s[3])\n'
     '                result.back()={s[1],1,1};\n'
     '    }\n'
     '    return result;\n'
     '}\n'),
    public=[([[[0, 1, 1, 5, 3], [1, 0, 0, 6, 6]]], [[1, 1, 2]]), ([[[0, 1, 0, 3, 2], [1, 3, 1, 3, 2]]], [[]]),
     ([[[1, 0, 0, 0, 4]]], [[]])],
    hidden=[([[[0, 4, -2, 3, 2], [0, 2, 0, 3, 2], [1, 1, 1, 1, 2]]], [[2, 1, 1]]),
     ([[[0, 1, 0, 5, 1], [1, 1, 1, 1, 2], [1, 1, 2, 1, 0]]], [[], []]),
     ([[[0, 1, -1, 2, 0], [1, -100000000, -100000000, 100000000, 100000000]]], [[1, 1, 2]]),
     ([[[0, 4, 1, 4, 3], [0, 7, 1, 4, 1], [1, 2, 0, 2, 5]]], [[7, 1, 5]]),
     ([[[0, 0, -1, 0, 3], [1, 3, 0, -4, 6]]], [[0, 1, 2]]),
     ([[[0, 2, 0, 1, 2], [1, 0, 0, 0, 3], [1, 0, 3, 0, 3]]], [[2, 2, 3], []])],
    runtime='cpp',
    extra="""
    Rows input, expected;
    for(int i=500;i>=1;--i) input.push_back({0,i,-1,1,i});
    for(int i=0;i<1500;++i) {
        input.push_back({1,0,0,0,1000});
        expected.push_back({1,1,1000});
    }
    if(solve(input)==expected) ++passed;
""",
)
