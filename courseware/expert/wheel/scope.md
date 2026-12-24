# 修改地图 · Python 构建配置、命令初始化和 Wheel 兼容标签

恢复 pyproject.toml 配置应用、多个构建命令的初始状态和 Wheel ABI 标签选择，让同一套打包工具在不同解释器配置下生成正确结果。

动态元数据、默认值与显式参数有优先级。兼容老接口的同时，还要避免全局状态污染下一次构建。

## 接口与文件

以下路径均相对 repo/。按入口到调用方的顺序核对缺失符号。还要检查导入、常量和注册项，不能只补空方法。具体约定见 docs/upstream.md。

- `setuptools/_core_metadata.py`　_include_extra, _write_provides_extra, single_line
- `setuptools/_distutils/_macos_compat.py`　bypass_compiler_fixup
- `setuptools/_distutils/archive_util.py`　核对现有接口、依赖与调用约定
- `setuptools/_distutils/ccompiler.py`　核对现有接口、依赖与调用约定
- `setuptools/_distutils/cmd.py`　copy_tree, ensure_string_list, get_command_name, run_command, warn
- `setuptools/_distutils/command/_framework_compat.py`　enabled, vars
- `setuptools/_distutils/command/build_clib.py`　核对现有接口、依赖与调用约定
- `setuptools/_distutils/command/build_ext.py`　_build_extensions_serial, _filter_build_errors, _get_module_name_for_symbol, _python_lib_dir, build_extension, build_extensions, check_extensions_list, finalize_options, get_export_symbols, get_ext_filename, get_ext_fullname, get_ext_fullpath, get_libraries, get_source_files, initialize_options, run, swig_sources
- `setuptools/_distutils/command/build_scripts.py`　initialize_options
- `setuptools/_distutils/command/install.py`　_get_implementation, _inject_headers, _load_scheme, _load_schemes, _load_sysconfig_schemes, _remove_set, _resolve_scheme, _scheme_attrs, _select_scheme
- `setuptools/_distutils/command/install_data.py`　_copy, finalize_options, initialize_options, run
- `setuptools/_distutils/command/install_headers.py`　finalize_options, initialize_options, run
- `setuptools/_distutils/command/install_lib.py`　build, byte_compile, finalize_options, initialize_options, install
- `setuptools/_distutils/compilers/C/base.py`　__init__, _fix_compile_args, _fix_lib_args, _fix_object_args, _get_cc_args, _need_link, _setup_compile, compile, detect_language, gen_lib_options, gen_preprocess_options, get_default_compiler, link_shared_object, mkpath, new_compiler, object_filenames, set_executable, set_executables, set_include_dirs, set_libraries, set_library_dirs, set_runtime_library_dirs, spawn
- `setuptools/_distutils/compilers/C/unix.py`　_compile, _fix_lib_args, link
- `setuptools/_distutils/dist.py`　get_command_class, get_command_packages, has_headers, run_command
- `setuptools/_distutils/extension.py`　__init__
- `setuptools/_distutils/spawn.py`　_inject_macos_ver, spawn
- `setuptools/_distutils/sysconfig.py`　_add_flags, _customize_macos, _extant, _get_python_inc_from_config, _get_python_inc_posix, _get_python_inc_posix_python, customize_compiler, get_python_inc
- `setuptools/_distutils/util.py`　_init_regex, _subst, _subst_compat, change_root, is_mingw, split_quoted, strtobool, subst_vars
- `setuptools/_entry_points.py`　by_group_and_name, ensure_valid, validate
- `setuptools/_itertools.py`　ensure_unique
- `setuptools/_normalization.py`　safe_extra, safer_name
- `setuptools/_path.py`　ensure_directory
- `setuptools/_shutil.py`　rmtree
- `setuptools/archive_util.py`　核对现有接口、依赖与调用约定
- `setuptools/command/_requirestxt.py`　_suffix_for
- `setuptools/command/bdist_egg.py`　核对现有接口、依赖与调用约定
- `setuptools/command/bdist_wheel.py`　get_abi_tag, safe_version, safer_version
- `setuptools/command/build_ext.py`　_get_internal_depends, build_extension, finalize_options, get_abi3_suffix, get_export_symbols, get_ext_filename, get_source_files, initialize_options, run, skip
- `setuptools/command/build_py.py`　__init__, assert_relative, is_module
- `setuptools/command/egg_info.py`　_already_tagged, _egg_basename, _safe_tags
- `setuptools/command/install_egg_info.py`　copytree, finalize_options, initialize_options, run, skimmer
- `setuptools/command/install_lib.py`　_gen_exclusion_paths, _get_SVEM_NSPs, copy_tree, get_exclusions, pf, run
- `setuptools/command/install_scripts.py`　核对现有接口、依赖与调用约定
- `setuptools/compat/py311.py`　_handler, shutil_rmtree
- `setuptools/config/_apply_pyprojecttoml.py`　_apply_project_table, _apply_tool_table, _copy_command_options, _handle_missing_dynamic, _noop, _normalise_cmd_options, _set_config, _unify_entry_points, _valid_command_options, apply, json_compatible_key
- `setuptools/config/_validate_pyproject/formats.py`　_disable_download
- `setuptools/config/pyprojecttoml.py`　_canonic_package_data, _ensure_dist, _expand_all_dynamic, _expand_cmdclass, _expand_data_files, _expand_directive, _expand_packages, _ignore_errors, _obtain, _obtain_classifiers, _obtain_dependencies, _obtain_entry_points, _obtain_optional_dependencies, _obtain_readme, _obtain_version, _process_field, _set_scripts, apply_configuration, expand, expand_configuration, load_file, read_configuration, validate
- `setuptools/discovery.py`　_analyse_flat_modules, _ignore_ext_modules
- `setuptools/dist.py`　_check_extra, _check_marker, assert_bool, check_entry_points, check_extras
- `setuptools/namespaces.py`　_get_all_ns_packages, install_namespaces
- `setuptools/warnings.py`　_should_enforce
- `setuptools/wheel.py`　核对现有接口、依赖与调用约定

## 本地验收范围

使用真实编译工具链打包 Wheel。覆盖纯 Python 包与本地扩展、ABI 标签、元数据、许可证与记录文件。无需在宿主机安装 GCC。

## 实验建议

在同一进程中依次构建纯 Python 包和包含扩展元数据的包，再逆序运行。检查构建结果、元数据和标签是否依赖执行顺序。

以上为离线验收子集，不代表完整上游成绩。未参与改动的依赖可在终端通过 python -m zipfile -l runtime.zip 查看。
