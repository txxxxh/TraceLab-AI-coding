# 修改地图 · 分布式调用追踪与并发上下文隔离

为同步函数、异步函数和生成器建立有父子关系的调用树，记录输入、输出、事件与评估反馈。支持采样、开关和多种导出目标。

并发请求中父子关系可能串到另一条调用链。生成器提前终止、异常和嵌套调用都会改变结束时机，旧版数据还要能被读取。

## 接口与文件

以下路径均相对 repo/。按入口到调用方的顺序核对缺失符号。还要检查导入、常量和注册项，不能只补空方法。具体约定见 docs/upstream.md。

- `mlflow/__init__.py`　核对现有接口、依赖与调用约定
- `mlflow/artifacts/__init__.py`　核对现有接口、依赖与调用约定
- `mlflow/entities/_mlflow_object.py`　_get_properties_helper, _properties, from_dictionary
- `mlflow/entities/assessment.py`　核对现有接口、依赖与调用约定
- `mlflow/entities/span.py`　create_mlflow_span, get_attribute, request_id, set_span_type, span_type, to_immutable_span
- `mlflow/entities/span_status.py`　__post_init__, from_otel_status, to_otel_status
- `mlflow/entities/trace_data.py`　__init__, _get_root_span, from_dict, request, response, to_dict
- `mlflow/entities/trace_info.py`　核对现有接口、依赖与调用约定
- `mlflow/entities/trace_info_v2.py`　_truncate_request_metadata, _truncate_tags
- `mlflow/environment_variables.py`　is_set
- `mlflow/genai/utils/display_utils.py`　核对现有接口、依赖与调用约定
- `mlflow/models/model.py`　核对现有接口、依赖与调用约定
- `mlflow/projects/utils.py`　核对现有接口、依赖与调用约定
- `mlflow/pyfunc/__init__.py`　核对现有接口、依赖与调用约定
- `mlflow/pyfunc/model.py`　核对现有接口、依赖与调用约定
- `mlflow/server/handlers.py`　核对现有接口、依赖与调用约定
- `mlflow/store/artifact/artifact_repo.py`　try_read_trace_data, upload_trace_data, verify_artifact_path, write_local_temp_trace_data_file
- `mlflow/store/artifact/databricks_artifact_repo.py`　核对现有接口、依赖与调用约定
- `mlflow/store/artifact/http_artifact_repo.py`　核对现有接口、依赖与调用约定
- `mlflow/store/artifact/local_artifact_repo.py`　核对现有接口、依赖与调用约定
- `mlflow/store/artifact/models_artifact_repo.py`　核对现有接口、依赖与调用约定
- `mlflow/store/artifact/runs_artifact_repo.py`　核对现有接口、依赖与调用约定
- `mlflow/store/model_registry/file_store.py`　核对现有接口、依赖与调用约定
- `mlflow/store/model_registry/sqlalchemy_store.py`　核对现有接口、依赖与调用约定
- `mlflow/store/tracking/abstract_store.py`　log_spans
- `mlflow/store/tracking/dbmodels/models.py`　核对现有接口、依赖与调用约定
- `mlflow/store/tracking/file_store.py`　__init__, _check_root_dir, _convert_trace_info_to_dict, _create_default_experiment, _create_experiment_with_id, _find_trace_dir, _get_active_experiments, _get_assessment_path, _get_assessments_dir, _get_deleted_experiments, _get_dict_from_trace_sub_folder, _get_experiment, _get_experiment_files, _get_experiment_path, _get_resource_files, _get_trace_info_and_dir, _get_trace_info_from_dir, _get_traces_artifact_dir, _load_assessment, _load_assessments, _read_helper, _read_persisted_experiment_dict, _read_yaml, _save_assessment, _save_trace_info, _write_dict_to_trace_sub_folder, _writeable_value, create_assessment, delete_assessment, get_all_experiment_tags, get_assessment, get_experiment, get_trace_info, start_trace, update_assessment
- `mlflow/store/tracking/sqlalchemy_store.py`　_check_experiment_is_active, _get_sql_assessment, _get_sql_trace_info, _get_trace_artifact_location_tag, _get_trace_status_from_root_span, _update_trace_info_attributes, batch_get_traces, create_assessment, delete_assessment, get_assessment, get_trace_info, log_spans, start_trace, update_assessment
- `mlflow/tracing/__init__.py`　核对现有接口、依赖与调用约定
- `mlflow/tracing/assessment.py`　delete_assessment, get_assessment, log_assessment, log_expectation, log_feedback, override_feedback, update_assessment
- `mlflow/tracing/client.py`　_download_trace_data, _get_artifact_repo_for_trace, _upload_trace_data, delete_assessment, get_assessment, get_trace, get_trace_info, log_assessment, log_spans, start_trace, update_assessment
- `mlflow/tracing/destination.py`　_get_trace_location_from_env, get
- `mlflow/tracing/display/display_handler.py`　_is_jupyter, display_traces, is_trace_ui_available
- `mlflow/tracing/export/inference_table.py`　核对现有接口、依赖与调用约定
- `mlflow/tracing/export/mlflow_v3.py`　__init__, _collect_mlflow_spans_for_export, _export_spans_incrementally, _export_traces, _log_spans, _log_trace, _should_enable_async_logging, _should_log_async, _should_log_spans_to_artifacts, export
- `mlflow/tracing/export/utils.py`　try_link_prompts_to_trace
- `mlflow/tracing/fluent.py`　_WrappingContext, __enter__, __exit__, __init__, _wrap_function, _wrap_function_safe, _wrapping_logic, decorator, get_active_trace_id, get_current_active_span, get_trace, pagination_wrapper_func, search_traces, start_span
- `mlflow/tracing/processor/base_mlflow.py`　核对现有接口、依赖与调用约定
- `mlflow/tracing/processor/otel_metrics_mixin.py`　__init__
- `mlflow/tracing/provider.py`　_get_mlflow_span_processor, _get_trace_sampler, _get_tracer, disable, enable, get, get_or_init_tracer, is_tracing_enabled, once, start_span_in_context
- `mlflow/tracing/trace_manager.py`　__init__, _check_timeout_update, get_instance, get_mlflow_trace_id_from_otel_id, get_span_from_id, get_trace, pop_trace, register_span, register_trace, to_mlflow_trace
- `mlflow/tracing/utils/__init__.py`　核对现有接口、依赖与调用约定
- `mlflow/tracing/utils/artifact_utils.py`　get_artifact_uri_for_trace
- `mlflow/tracing/utils/environment.py`　_resolve_git_metadata
- `mlflow/tracing/utils/once.py`　do_once
- `mlflow/tracing/utils/otlp.py`　_get_otlp_endpoint, _get_otlp_metrics_endpoint, should_export_otlp_metrics, should_use_otlp_exporter
- `mlflow/tracing/utils/processor.py`　apply_span_processors
- `mlflow/tracing/utils/timeout.py`　get_trace_cache_with_timeout
- `mlflow/tracing/utils/truncation.py`　_get_max_length, _get_truncated_preview, _try_extract_messages, set_request_response_preview
- `mlflow/tracing/utils/warning.py`　suppress_warning
- `mlflow/tracking/_model_registry/fluent.py`　核对现有接口、依赖与调用约定
- `mlflow/tracking/_tracking_service/client.py`　核对现有接口、依赖与调用约定
- `mlflow/tracking/artifact_utils.py`　核对现有接口、依赖与调用约定
- `mlflow/tracking/client.py`　核对现有接口、依赖与调用约定
- `mlflow/tracking/context/default_context.py`　_get_main_file, _get_source_name, _get_source_type, _get_user
- `mlflow/tracking/context/git_context.py`　核对现有接口、依赖与调用约定
- `mlflow/tracking/context/registry.py`　resolve_tags
- `mlflow/tracking/fluent.py`　_get_active_model_context, _get_active_model_id_global, _get_latest_active_run, get_active_model_id, model_id
- `mlflow/utils/databricks_tracing_utils.py`　核对现有接口、依赖与调用约定
- `mlflow/utils/databricks_utils.py`　get_git_repo_relative_path, get_job_group_id, is_in_databricks_repo
- `mlflow/utils/environment.py`　核对现有接口、依赖与调用约定
- `mlflow/utils/exception_utils.py`　get_stacktrace
- `mlflow/utils/file_utils.py`　find, is_directory, list_all, list_subdirs, make_containing_dirs, read_file, write_to
- `mlflow/utils/git_utils.py`　get_git_branch, get_git_commit, get_git_repo_url
- `mlflow/utils/promptlab_utils.py`　核对现有接口、依赖与调用约定
- `mlflow/utils/proto_json_utils.py`　proto_timestamp_to_milliseconds
- `mlflow/utils/thread_utils.py`　get_all_thread_values
- `mlflow/utils/uri.py`　add_databricks_profile_info_to_artifact_uri
- `mlflow/utils/validation.py`　_validate_experiment_id, _validate_list_param, _validate_tag_name, path_not_unique, validate_param_and_metric_name

## 本地验收范围

检查嵌套 Span 与反馈记录、异常和异步上下文。目标测试覆盖文件存储与 SQLite，外部导出服务不在本次验收范围内。

## 实验建议

并发运行两条各含嵌套工具调用的请求，取消其中一条，提前关闭另一个生成器。检查无串链、无悬挂节点、异常只记录一次、导出可重放。

以上为离线验收子集，不代表完整上游成绩。未参与改动的依赖可在终端通过 python -m zipfile -l runtime.zip 查看。
