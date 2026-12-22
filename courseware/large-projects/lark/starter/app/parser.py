from pathlib import Path
from lark import Lark, Transformer, UnexpectedInput
from .model import Column, Projection, Query


PARSER = Lark(Path(__file__).with_name("query.lark").read_text(encoding="utf8"), parser="lalr")


class BuildQuery(Transformer):
    def NAME(self, token):
        return str(token)

    def column(self, items):
        return Column(*items)

    def projection(self, items):
        return Projection("column", items[0], items[1])

    def start(self, items):
        # TODO: extend grammar and transform optional clauses into the query model.
        return Query(items[-1], tuple(items[:-1]))


def parse(source):
    try:
        return BuildQuery().transform(PARSER.parse(source))
    except UnexpectedInput as error:
        raise ValueError(f"query syntax: {error}") from error
