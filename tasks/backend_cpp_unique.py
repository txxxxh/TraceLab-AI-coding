"""C++ language task used to exercise the native-code runner."""

TASK = {
    "id": "backend-cpp-unique", "order": 19, "role": "后端工程师",
    "title": "C++：稳定去重整数序列", "level": "初级", "type": "algorithm",
    "tags": ["cpp", "vector", "unordered-set"], "duration_minutes": 30,
    "description": "使用 C++ 实现 stable_unique，在去重的同时保留元素首次出现的顺序。",
    "checklist": ["保持首次出现顺序", "正确处理空 vector", "支持负数", "避免修改输入参数"],
    "starter": {
        "README.md": "# C++ 稳定去重\n\n在 `src/unique.cpp` 中实现 `std::vector<int> stable_unique(const std::vector<int>& values);`。\n\n结果只保留每个整数第一次出现的位置，且不得修改输入。评测使用 C++20。\n",
        "src/unique.cpp": """#include <vector>\n\nstd::vector<int> stable_unique(const std::vector<int>& values) {\n    // TODO: implement\n    return {};\n}\n""",
        "tests/test_unique.cpp": """#include <iostream>\n+#include <vector>\n+std::vector<int> stable_unique(const std::vector<int>& values);\n+int main() {\n+    int passed = 0;\n+    passed += stable_unique({1, 2, 1, 3, 2}) == std::vector<int>({1, 2, 3});\n+    passed += stable_unique({}) == std::vector<int>({});\n+    passed += stable_unique({7, 7, 7}) == std::vector<int>({7});\n+    std::cout << \"TRACELAB_RESULT \" << passed << \" 3\\n\";\n+    return passed == 3 ? 0 : 1;\n+}\n""",
    },
    "editable": ["src/unique.cpp"],
    "hidden_tests": """#include <iostream>\n+#include <vector>\n+std::vector<int> stable_unique(const std::vector<int>& values);\n+int main() {\n+    int passed = 0;\n+    passed += stable_unique({-1, 0, -1, -2, 0}) == std::vector<int>({-1, 0, -2});\n+    std::vector<int> input = {3, 2, 3, 1}; const auto original = input;\n+    passed += stable_unique(input) == std::vector<int>({3, 2, 1});\n+    passed += input == original;\n+    std::cout << \"TRACELAB_RESULT \" << passed << \" 3\\n\";\n+    return passed == 3 ? 0 : 1;\n+}\n""",
    "hidden_test_path": "tests/hidden_unique.cpp",
    "test_count_per_suite": 3,
    "entry": {"file": "src/unique.cpp", "function": "stable_unique"},
    "runtime": "cpp", "image": "tracelab-gcc-runner:14-v1",
    "test_command": ["sh", "-c", "g++ -std=c++20 -Wall -Wextra -Werror -pedantic src/unique.cpp tests/test_unique.cpp -o /tmp/public && /tmp/public"],
    "hidden_test_command": ["sh", "-c", "g++ -std=c++20 -Wall -Wextra -Werror -pedantic src/unique.cpp tests/hidden_unique.cpp -o /tmp/hidden && /tmp/hidden"],
}
