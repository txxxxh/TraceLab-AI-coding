import sqlparse
from sqlparse import sql, tokens as T
from sqlparse.engine.statement_splitter import StatementSplitter

SAMPLE = {"sql":"select 1;"}
EXPECTED = [{"text":"select 1;","type":"SELECT"}]

class Scripts(unittest.TestCase):
    def test_stream_budget(self):
        def stream():
            yield T.Keyword.DML,"SELECT"
            yield T.Punctuation,";"
            yield T.Whitespace," "
            yield T.Keyword.DML,"DELETE"
            raise AssertionError("read too far")
        self.assertEqual(str(next(StatementSplitter().process(stream()))),"SELECT; ")

    def test_procedure(self):
        code = "CREATE PROCEDURE p() BEGIN SELECT 1; SELECT 2; END; SELECT 3;"
        self.assertEqual(sqlparse.split(code),[code[:-10],"SELECT 3;"])

    def test_tree(self):
        code = "select a, f((b+c), d) as s from t where k in (1,2) and x=2"
        root = sqlparse.parse(code)[0]
        def check(group):
            for child in group:
                self.assertIs(child.parent,group)
                if child.is_group:
                    check(child)
        check(root)
        self.assertEqual("".join(t.value for t in root.flatten()),code)
        self.assertTrue(any(isinstance(t,sql.Where) for t in root))
        fields = next(t for t in root if isinstance(t,sql.IdentifierList))
        self.assertEqual(list(fields.get_identifiers())[1].get_alias(),"s")

    def test_reuse(self):
        root = sql.TokenList([sql.Token(T.Name,c) for c in "abcd"])
        group = root.group_tokens(sql.Identifier,0,2,include_end=False)
        self.assertEqual(str(group),"ab")
        self.assertIs(root.group_tokens(sql.Identifier,0,1,extend=True),group)
        self.assertEqual(group.value,"abc")
        self.assertEqual(str(root),"abcd")
        self.assertIs(group.tokens[-1].parent,group)

    def test_batch(self):
        text = "".join("SELECT 'a;b', (1+2) AS v; -- tail\n" for _ in range(300))
        rows = sqlparse.parse(text)
        self.assertEqual(len(rows),300)
        self.assertEqual("".join(map(str,rows)),text)
        self.assertEqual(sqlparse.format("select a from t",keyword_case="upper",reindent=True),"SELECT a\nFROM t")
