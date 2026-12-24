# 修改地图 · 多维坐标变换、索引选择与数据合并

补全坐标变换、坐标容器、索引过滤、合并与展示相关接口。保证多维数据重排后，坐标、数据值和索引仍对应。

同一维度可能带有多个关联坐标。按标签选择、冲突检测和合并顺序不能破坏索引完整性。

## 接口与文件

以下路径均相对 repo/。按入口到调用方的顺序核对缺失符号。还要检查导入、常量和注册项，不能只补空方法。具体约定见 docs/upstream.md。

- `xarray/coding/frequencies.py`　核对现有接口、依赖与调用约定
- `xarray/coding/times.py`　核对现有接口、依赖与调用约定
- `xarray/compat/array_api_compat.py`　_get_single_namespace, get_array_namespace
- `xarray/computation/apply_ufunc.py`　核对现有接口、依赖与调用约定
- `xarray/core/common.py`　sizes
- `xarray/core/coordinate_transform.py`　__init__, forward, generate_coords, reverse
- `xarray/core/coordinates.py`　assert_coordinate_consistent, from_xindex, sizes
- `xarray/core/dataarray.py`　核对现有接口、依赖与调用约定
- `xarray/core/dataset.py`　核对现有接口、依赖与调用约定
- `xarray/core/dataset_utils.py`　核对现有接口、依赖与调用约定
- `xarray/core/datatree.py`　核对现有接口、依赖与调用约定
- `xarray/core/dtypes.py`　_is_numpy_subdtype, is_datetime_like, isdtype
- `xarray/core/duck_array_ops.py`　array_all, array_any, asarray, astype, isnull, lazy_array_equiv, ravel, reshape
- `xarray/core/formatting.py`　_element_formatter, _get_indexer_at_least_n_items, array_repr, dim_summary_limited, first_n_items, format_array_flat, format_items, last_n_items, render_human_readable_nbytes, short_data_repr
- `xarray/core/formatting_html.py`　核对现有接口、依赖与调用约定
- `xarray/core/groupby.py`　核对现有接口、依赖与调用约定
- `xarray/core/indexes.py`　_apply_indexes, filter_indexes_from_coords, isel_indexes, should_add_coord_to_array
- `xarray/core/indexing.py`　_arrayize_outer_indexer, _arrayize_vectorized_indexer, _assert_not_chunked_indexer, _check_bounds, _expand_slice, _posify_indices, apply_indexer, as_indexable, as_integer_slice, as_tuple, expanded_indexer, group_indexers_by_index, map_index_queries, merge_sel_results, normalize_slice, set_with_indexer, tuple
- `xarray/core/nputils.py`　__init__, _advanced_indexer_subspaces, _is_contiguous
- `xarray/core/utils.py`　dict_equiv, drop_dims_from_indexers, size, update
- `xarray/core/variable.py`　_broadcast_compat_variables, _unified_dims
- `xarray/groupers.py`　核对现有接口、依赖与调用约定
- `xarray/namedarray/core.py`　_raise_if_any_duplicate_dimensions
- `xarray/namedarray/pycompat.py`　to_duck_array
- `xarray/namedarray/utils.py`　drop_missing_dims, infix_dims
- `xarray/structure/concat.py`　核对现有接口、依赖与调用约定
- `xarray/structure/merge.py`　_assert_compat_valid, _assert_prioritized_valid, collect_from_coordinates, merge_attrs, merge_collected, merge_coordinates_without_align, unique_variable

## 本地验收范围

检查坐标变换、按标签选择、数组表示与相等性。关注关联坐标与维度的一致性。未运行完整的 Xarray 后端矩阵。

## 实验建议

让两组坐标覆盖相同区域但维度顺序不同。先变换再选择，与显式算出的目标位置比对，并测试索引冲突时原对象是否被改写。

以上为离线验收子集，不代表完整上游成绩。未参与改动的依赖可在终端通过 python -m zipfile -l runtime.zip 查看。
