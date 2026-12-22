import sqlparse
from sqlparse.sql import Identifier

class Parsing(unittest.TestCase):
    def test_quotes(self):
        self.assertEqual(sqlparse.split("SELECT ';'; SELECT 2"),["SELECT ';';","SELECT 2"])

    def test_alias(self):
        stmt = sqlparse.parse("select a.b as c from t")[0]
        field = next(t for t in stmt if isinstance(t,Identifier))
        self.assertEqual((field.get_parent_name(),field.get_real_name(),field.get_alias()),("a","b","c"))
