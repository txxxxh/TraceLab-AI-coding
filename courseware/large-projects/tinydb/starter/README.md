# TinyDB 文档数据库事务与索引扩展

本工程保留 TinyDB v4.8.2 原始 Python 包（`tinydb/`），在其真实存储、数据库与表接口上新增 `app/` 扩展层。只读上游代码采用 MIT 许可，参见 `LICENSE-TinyDB`。

来源：<https://github.com/msiemens/tinydb/tree/10644a0e07ad180c5b756aba272ee6b0dbd12df8>。

必读文档：

- `docs/01-requirements.md`：事务、数据类型、存储与外部接口。
- `docs/02-index.md`：索引协议、查询规划与批处理。
- `docs/03-workloads.md`：性能基准、故障注入与交付。
- `docs/04-assessment.md`：测试和评分要求。

运行 `python -B -m unittest discover -s tests -v`。入口 `app/store.py` 的 `Store`，批处理入口 `app/batch.py` 的 `execute`。在 `app/report.md` 中记录实验。
