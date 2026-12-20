from ._upstream import upstream

TASK = upstream(
    "sqlparse", "andialbrecht/sqlparse", "ec0af5bf6345750d84274bc5c857d4a75b88619b",
    "sqlparse 脚本切分与无损语法树重建", 93, "_group_matching",
    ["实现流式语句切分","恢复嵌套分组与父指针","修复别名与格式化","验证流式读取预算"],
)
