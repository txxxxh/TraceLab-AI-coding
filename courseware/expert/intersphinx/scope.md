# 修改地图 · 跨文档站点的符号索引与引用解析

为多个独立构建的文档站点实现跨站引用。加载不同版本的 objects.inv，读取压缩索引，处理过期缓存，并从多个项目中找到正确的链接目标。

同名符号、显式指定的目标站点、域回退和相对路径解析会互相影响。要让命令行工具与实际文档构建得到一致结果。

## 接口与文件

以下路径均相对 repo/。按入口到调用方的顺序核对缺失符号。还要检查导入、常量和注册项，不能只补空方法。具体约定见 docs/upstream.md。

- `sphinx/domains/javascript.py`　get_full_qualified_name
- `sphinx/ext/intersphinx/__init__.py`　核对现有接口、依赖与调用约定
- `sphinx/ext/intersphinx/_cli.py`　inspect_main
- `sphinx/ext/intersphinx/_load.py`　_fetch_inventory_data, _fetch_inventory_file, _fetch_inventory_group, _fetch_inventory_url, _get_safe_url, _load_inventory, _strip_basic_auth, from_config, load_mappings
- `sphinx/ext/intersphinx/_resolve.py`　_create_element_from_result, _resolve_reference, _resolve_reference_in_domain, _resolve_reference_in_domain_by_target, install_dispatcher, inventory_exists, missing_reference, resolve_reference_any_inventory, resolve_reference_detect_inventory, resolve_reference_in_inventory
- `sphinx/ext/intersphinx/_shared.py`　cache, clear, main_inventory, named_inventory
- `sphinx/util/inventory.py`　__contains__, __getstate__, _loads_v2, loads
- `sphinx/util/requests.py`　get, get_redirect_target, request

## 本地验收范围

覆盖多版本库存、压缩、缓存、CLI、域内和跨项目解析。使用容器内的本地模拟 HTTP 服务，不依赖真实外网。

## 实验建议

两个库定义同名函数，一份索引过期，另一份更新了锚点。分别做冷构建、增量构建及显式站点引用，核对链接与缓存读写次数。

以上为离线验收子集，不代表完整上游成绩。未参与改动的依赖可在终端通过 python -m zipfile -l runtime.zip 查看。
