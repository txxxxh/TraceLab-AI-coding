# 修改地图 · 实验追踪与模型版本的双存储一致性

从客户端和便捷 API 创建、查询和管理模型记录。维护实验、运行、指标、参数和标签之间的关联，覆盖文件存储与 SQL 存储入口。

同一个请求可能经过多层 API。需要保证模型状态、过滤排序、分页和错误语义在不同入口下保持一致。

## 接口与文件

以下路径均相对 repo/。按入口到调用方的顺序核对缺失符号。还要检查导入、常量和注册项，不能只补空方法。具体约定见 docs/upstream.md。

- `mlflow/__init__.py`　核对现有接口、依赖与调用约定
- `mlflow/entities/_mlflow_object.py`　_get_properties_helper, _properties, from_dictionary
- `mlflow/entities/run_info.py`　check_run_is_active
- `mlflow/models/model.py`　核对现有接口、依赖与调用约定
- `mlflow/pyfunc/__init__.py`　核对现有接口、依赖与调用约定
- `mlflow/pyfunc/model.py`　核对现有接口、依赖与调用约定
- `mlflow/store/artifact/local_artifact_repo.py`　核对现有接口、依赖与调用约定
- `mlflow/store/model_registry/file_store.py`　核对现有接口、依赖与调用约定
- `mlflow/store/tracking/file_store.py`　_check_root_dir, _find_model_root, _find_run_root, _get_active_experiments, _get_all_metrics, _get_all_model_metrics, _get_all_model_params, _get_all_model_tags, _get_all_params, _get_all_tags, _get_deleted_experiments, _get_experiment, _get_experiment_files, _get_experiment_path, _get_metric_path, _get_model_artifact_dir, _get_model_dict, _get_model_dir, _get_model_info_from_dir, _get_model_metric_path, _get_model_metrics_from_file, _get_resource_files, _get_run_dir, _get_run_files, _get_run_info, _get_run_info_from_dir, _get_tag_from_file, _has_experiment, _list_models, _log_model_metric, _log_run_metric, _make_persisted_model_dict, _read_helper, _read_persisted_experiment_dict, _read_persisted_run_info_dict, _read_yaml, _writeable_value, create_logged_model, delete_logged_model, delete_logged_model_tag, finalize_logged_model, get_all_experiment_tags, get_experiment, get_logged_model, log_batch, log_logged_model_params, log_metric, search_logged_models, set_logged_model_tags
- `mlflow/store/tracking/sqlalchemy_store.py`　create_logged_model
- `mlflow/tracking/_tracking_service/client.py`　create_logged_model
- `mlflow/tracking/client.py`　_create_logged_model
- `mlflow/tracking/fluent.py`　_create_logged_model, _initialize_logged_model, initialize_logged_model
- `mlflow/utils/file_utils.py`　append_to, find, is_directory, list_all, list_subdirs, make_containing_dirs, read_file, read_file_lines, write_to
- `mlflow/utils/search_utils.py`　_Sorter, _invalid_statement_token_search_experiments, _invalid_statement_token_search_runs, _trim_backticks, filter_logged_models, model_has_metrics_on_datasets, model_matches, paginate, parse_order_by_for_logged_models, parse_order_by_for_search_experiments
- `mlflow/utils/validation.py`　_validate_experiment_id, _validate_logged_model_name, _validate_param, _validate_param_name, _validate_tag_name, bad_character_message, exceeds_maximum_length, invalid_value, missing_value
- `mlflow/utils/yaml_utils.py`　read_yaml, write_yaml

## 本地验收范围

验证 FileStore 中模型创建、检索、分页、参数、指标和状态，并保留客户端调用约定。SQL 入口作为兼容性需求，未运行完整后端回归。

## 实验建议

同一批事件写入两个后端，重启后按同一条件分页，校验稳定顺序、边界记录和错误结果。另测批处理中出现非法参数时是否留下部分写入。

以上为离线验收子集，不代表完整上游成绩。未参与改动的依赖可在终端通过 python -m zipfile -l runtime.zip 查看。
