from ._upstream import upstream

TASK = upstream(
    "markdown", "Python-Markdown/markdown", "da03cd646d00a77786ae1e0bc79b01a5539852bc",
    "Python-Markdown 出版管线与跨文档状态隔离", 92, "parseBlocks",
    ["恢复块级解析调度","修复表格与脚注","重建标题目录","验证批次隔离与规模"],
)
