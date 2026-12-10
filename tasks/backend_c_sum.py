"""C language task used to exercise the native-code runner."""

TASK = {
    "id": "backend-c-sum", "order": 18, "role": "后端工程师",
    "title": "C：安全计算整数数组之和", "level": "初级", "type": "algorithm",
    "tags": ["c", "array", "integer"], "duration_minutes": 30,
    "description": "使用 C 实现 sum_array，正确处理空数组、负数以及超出 int 范围的求和结果。",
    "checklist": ["使用 long long 累加", "不越界访问数组", "正确处理 length=0", "通过公开与隐藏测试"],
    "starter": {
        "README.md": "# C 数组求和\n\n在 `src/sum.c` 中实现 `long long sum_array(const int *values, size_t length);`。\n\n`length` 为 0 时返回 0；其余情况返回全部元素之和。评测使用 C17，并开启严格编译警告。\n",
        "src/sum.c": """#include <stddef.h>\n\nlong long sum_array(const int *values, size_t length) {\n    /* TODO: implement */\n    return 0;\n}\n""",
        "tests/test_sum.c": """#include <stddef.h>\n+#include <stdio.h>\n+long long sum_array(const int *values, size_t length);\n+int main(void) {\n+    int passed = 0; int a[] = {1, 2, 3, 4}; int b[] = {-8, 3, 2};\n+    passed += sum_array(a, 4) == 10; passed += sum_array(b, 3) == -3;\n+    passed += sum_array(NULL, 0) == 0;\n+    printf(\"TRACELAB_RESULT %d 3\\n\", passed);\n+    return passed == 3 ? 0 : 1;\n+}\n""",
    },
    "editable": ["src/sum.c"],
    "hidden_tests": """#include <limits.h>\n+#include <stddef.h>\n+#include <stdio.h>\n+long long sum_array(const int *values, size_t length);\n+int main(void) {\n+    int passed = 0; int one[] = {42}; int large[] = {INT_MAX, INT_MAX};\n+    int mixed[] = {INT_MIN, INT_MAX, 1};\n+    passed += sum_array(one, 1) == 42;\n+    passed += sum_array(large, 2) == 2LL * INT_MAX;\n+    passed += sum_array(mixed, 3) == 0;\n+    printf(\"TRACELAB_RESULT %d 3\\n\", passed);\n+    return passed == 3 ? 0 : 1;\n+}\n""",
    "hidden_test_path": "tests/hidden_sum.c",
    "test_count_per_suite": 3,
    "entry": {"file": "src/sum.c", "function": "sum_array"},
    "runtime": "c", "image": "tracelab-gcc-runner:14-v1",
    "test_command": ["sh", "-c", "gcc -std=c17 -Wall -Wextra -Werror -pedantic src/sum.c tests/test_sum.c -o /tmp/public && /tmp/public"],
    "hidden_test_command": ["sh", "-c", "gcc -std=c17 -Wall -Wextra -Werror -pedantic src/sum.c tests/hidden_sum.c -o /tmp/hidden && /tmp/hidden"],
}
