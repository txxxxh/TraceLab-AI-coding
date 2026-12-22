from ._upstream import upstream

TASK = upstream(
    "networkx", "networkx/networkx", "2acf1590f82757c01a57b81b8c5dfb79e60aa416",
    "NetworkX 多源路由与负权路径恢复", 91, "_build_paths_from_predecessors",
    ["恢复双向搜索与截断","恢复多源距离和前驱","识别可达负环","惰性枚举简单路径","实现回放器与访问量基准"],
)
