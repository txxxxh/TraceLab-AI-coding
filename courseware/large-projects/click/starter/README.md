# Click 增量工作流执行器

本题保留 Click 8.2.1 的 `click/` 完整原始源码，授权见 `LICENSE-Click`。
来源：<https://github.com/pallets/click/tree/fd183b2ced1cb5857784fe7fb22f4982f671f098>。

在 `app/` 中实现工作流执行器，使用真实 Click 命令、配置和测试接口。考官从正常命令入口验证真实文件产物及增量构建行为。

- `docs/01-manifest.md`：清单、配置、路径协议。
- `docs/02-execution.md`：依赖计划、动作、缓存与外部入口。
- `docs/03-workloads.md`：工作负载、错误恢复和交付。
- `docs/04-assessment.md`：验收规则。

运行命令：`python -B -m app.cli --workspace <path> plan <target>` 或 `python -B -m app.cli --workspace <path> run <target>`。
公开测试：`python -B -m unittest discover -s tests -v`。
