# 修改地图 · 多语种书目导入与字段关联

同一条日文或中文书目，用二进制 MARC 和 MARCXML 导入后，原文标题、转写标题和作者可能对不上。统一两种格式的读取接口，并把 880 字段关联回正确的书目实体。

一条记录有多个作者时，必须按字段号和出现序号配对。还要处理只有原文出版地、存在多个控制字段、原文和转写副标题同时存在等情况。

## 接口与文件

以下路径均相对 repo/。按入口到调用方的顺序核对缺失符号。还要检查导入、常量和注册项，不能只补空方法。具体约定见 docs/upstream.md。

- `openlibrary/catalog/marc/get_subjects.py`　核对现有接口、依赖与调用约定
- `openlibrary/catalog/marc/marc_base.py`　MarcFieldBase, get_all_subfields, get_contents, get_control, get_linkage, get_lower_subfield_values, get_subfield_values, get_subfields, ind1, ind2, read_fields
- `openlibrary/catalog/marc/marc_binary.py`　核对现有接口、依赖与调用约定
- `openlibrary/catalog/marc/marc_xml.py`　核对现有接口、依赖与调用约定
- `openlibrary/catalog/marc/parse.py`　name_from_list, publish_date, publish_place, publisher_name, title_from_list
- `openlibrary/catalog/marc/parse_xml.py`　核对现有接口、依赖与调用约定

## 本地验收范围

统一 XML 与二进制字段访问。依子字段 6 的标签与序号配对 880 项，保留不同文字的题名、作者及出版项。覆盖无配对项、重复控制字段和旧记录。使用原题指定的 11 个待修复用例和 53 个回归用例。

## 实验建议

把同一本书分别编码为二进制和 XML，交换两位作者的字段顺序，再加一个无配对的出版项。比较两次导入的标题、作者归属和出版地，检查原有别名是否被覆盖。

以上为离线验收子集，不代表完整上游成绩。未参与改动的依赖可在终端通过 python -m zipfile -l runtime.zip 查看。
