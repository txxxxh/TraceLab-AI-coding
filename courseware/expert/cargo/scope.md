# 修改地图 · 把 Rust 项目转换为 Meson 构建定义

让 Meson 读懂 Cargo.toml、Cargo.lock 和工作区配置，识别依赖来源、版本范围、特性与按平台启用的条件，生成可供构建系统继续使用的结构化结果。

版本约束和平台表达式分别有自己的语法。清单继承、依赖重命名和目标平台差异会同时影响最终依赖集合。

## 接口与文件

以下路径均相对 repo/。按入口到调用方的顺序核对缺失符号。还要检查导入、常量和注册项，不能只补空方法。具体约定见 docs/upstream.md。

- `mesonbuild/cargo/cfg.py`　eval_cfg, parse
- `mesonbuild/cargo/interpreter.py`　_dependency_name, _parse_git_url, load_cargo_lock
- `mesonbuild/cargo/manifest.py`　inheritable, system_dependencies, to_arguments
- `mesonbuild/cargo/toml.py`　load_toml
- `mesonbuild/cargo/version.py`　api, convert
- `mesonbuild/wrap/wrap.py`　add_provided_dep

## 本地验收范围

覆盖 TOML 读取、平台条件语法树与求值、Cargo 版本约束、工作区清单和锁文件映射。离线检查生成结构，无需下载 Rust 包。

## 实验建议

同一工作区分别指定 Linux 和 Windows 目标，组合嵌套条件、冲突版本和重命名依赖。打乱清单条目后检查依赖选择是否稳定。

以上为离线验收子集，不代表完整上游成绩。未参与改动的依赖可在终端通过 python -m zipfile -l runtime.zip 查看。
