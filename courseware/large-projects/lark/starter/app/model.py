from dataclasses import dataclass


@dataclass(frozen=True)
class Column:
    table: str
    field: str

    @property
    def key(self):
        return f"{self.table}.{self.field}"


@dataclass(frozen=True)
class Projection:
    kind: str
    column: Column | None
    alias: str


@dataclass(frozen=True)
class Predicate:
    column: Column
    operator: str
    value: object = None


@dataclass(frozen=True)
class Join:
    table: str
    left: Column
    right: Column


@dataclass(frozen=True)
class Query:
    source: str
    projections: tuple[Projection, ...]
    join: Join | None = None
    predicates: tuple[Predicate, ...] = ()
    groups: tuple[Column, ...] = ()
    order: tuple[str, str] | None = None
    limit: int | None = None
