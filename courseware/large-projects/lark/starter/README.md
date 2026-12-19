# Lark 查询语言编译器与执行引擎

本工程保留 Lark 1.2.2 的原始 Python 包、语法定义和解析器源码。来源：<https://github.com/lark-parser/lark/tree/acfe33d943a1310f3ca26145eb2896bc5c4955c9>。授权见 `LICENSE-Lark` 及 `lark/tools/standalone.py` 自带授权。

- `docs/01-language.md`：查询语言、语法树及数据契约。
- `docs/02-engine.md`：执行算子和优化规则。
- `docs/03-workloads.md`：查询基准、差分验证及交付。
- `docs/04-assessment.md`：验收规则。

入口 `app.engine.execute(source, tables)`，或 `python -B -m app.cli query.txt tables.json`。
运行公开测试：`python -B -m unittest discover -s tests -v`。
