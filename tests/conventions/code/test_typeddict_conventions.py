from __future__ import annotations

import ast
from collections import defaultdict
from pathlib import Path
from typing import Dict, Iterator, List, Set, Tuple

import pytest

PROJECT_ROOT = Path(__file__).parents[3]
PYTHON_FILES = sorted(path for folder in ("src", "scripts", "tests") for path in (PROJECT_ROOT / folder).rglob("*.py"))
RAW_DICT_PACKAGES = ("src/storage",)
INTERNALS = "internals"
# SQLAlchemy only takes its private `_NamingSchemaTD` (or a mapping) as a naming convention. The mentions are a lookup
# table matched against the article texts.
KEPT_DICTS = {
    "src/storage/tables/base.py": {"NAMING_CONVENTION"},
    "src/storage/repositories/metrics/metric_deriver.py": {"MENTION_PROVIDERS"},
}
# The table options name columns and settings of the DDL: a key shared with a data row is a coincidence.
OPTIONS = "src/storage/tables"


def relative(path: Path) -> str:
    return path.relative_to(PROJECT_ROOT).as_posix()


def class_nodes(paths: List[Path]) -> Iterator[Tuple[Path, ast.ClassDef]]:
    for path in paths:
        for node in ast.parse(path.read_text(encoding="utf-8")).body:
            if isinstance(node, ast.ClassDef):
                yield path, node


def base_names(node: ast.ClassDef) -> Set[str]:
    return {ast.unparse(base).rsplit(".", 1)[-1] for base in node.bases}


def typeddict_classes(paths: List[Path]) -> List[Tuple[Path, ast.ClassDef]]:
    """Get every TypedDict class: those deriving from `TypedDict`, then from another TypedDict, by name."""
    classes = list(class_nodes(paths))
    names = {"TypedDict"}
    found: Dict[int, Tuple[Path, ast.ClassDef]] = {}
    grown = True
    while grown:
        grown = False
        for path, node in classes:
            if id(node) not in found and base_names(node) & names:
                found[id(node)] = (path, node)
                names.add(node.name)
                grown = True
    return list(found.values())


def declared_fields(node: ast.ClassDef) -> List[Tuple[str, str]]:
    """Get the fields a TypedDict declares itself, with their annotation (`NotRequired` when the class is not total)."""
    total = not any(
        keyword.arg == "total" and isinstance(keyword.value, ast.Constant) and keyword.value.value is False
        for keyword in node.keywords
    )
    fields = []
    for item in node.body:
        if isinstance(item, ast.AnnAssign) and isinstance(item.target, ast.Name):
            annotation = ast.unparse(item.annotation)
            if not total and not annotation.startswith("NotRequired["):
                annotation = f"NotRequired[{annotation}]"
            fields.append((item.target.id, annotation))
    return fields


def ancestors(node: ast.ClassDef, by_name: Dict[str, ast.ClassDef]) -> Set[str]:
    """Get the names of the TypedDicts a TypedDict derives from, directly or not."""
    found: Set[str] = set()
    for name in base_names(node):
        if name in by_name and name not in found:
            found |= {name, *ancestors(by_name[name], by_name)}
    return found


def attributes(node: ast.ClassDef, by_name: Dict[str, ast.ClassDef]) -> Set[Tuple[str, str]]:
    """Get every attribute of a TypedDict, its inherited ones included."""
    inherited = {field for name in base_names(node) if name in by_name for field in attributes(by_name[name], by_name)}
    return inherited | set(declared_fields(node))


def missing_inheritance(nodes: List[ast.ClassDef]) -> List[str]:
    """Get the pairs of TypedDicts where one holds every attribute of the other without deriving from it."""
    by_name = {node.name: node for node in nodes}
    shapes = {node.name: attributes(node, by_name) for node in nodes}
    lineage = {node.name: ancestors(node, by_name) for node in nodes}
    return [
        f"{wider} holds every attribute of {narrower} but does not derive from it"
        for narrower, fields in shapes.items()
        for wider, others in shapes.items()
        if narrower != wider and fields and fields <= others and narrower not in lineage[wider]
    ]


def raw_dicts(source: str, kept: Set[str]) -> List[str]:
    """Get the dictionaries with a fixed set of string keys of a module: dict displays and `dict(key=...)` calls."""
    tree = ast.parse(source)
    exempt = {
        id(child)
        for node in ast.walk(tree)
        if isinstance(node, (ast.Assign, ast.AnnAssign))
        and any(isinstance(target, ast.Name) and target.id in kept for target in ast.walk(node))
        for child in ast.walk(node)
    }
    violations = []
    for node in ast.walk(tree):
        if id(node) in exempt:
            continue
        if (
            isinstance(node, ast.Dict)
            and node.keys
            and all(isinstance(key, ast.Constant) and isinstance(key.value, str) for key in node.keys)
        ):
            keys = ", ".join(repr(key.value) for key in node.keys if isinstance(key, ast.Constant))
            violations.append(f"line {node.lineno}: a dictionary of fixed keys ({keys}) must be a TypedDict")
        elif isinstance(node, ast.Call) and ast.unparse(node.func) == "dict" and node.keywords:
            violations.append(f"line {node.lineno}: `dict(...)` of fixed keys must be a TypedDict")
    return violations


TYPEDDICTS = typeddict_classes(PYTHON_FILES)
RAW_DICT_FILES = sorted(
    path
    for package in RAW_DICT_PACKAGES
    for path in (PROJECT_ROOT / package).rglob("*.py")
    if INTERNALS not in path.relative_to(PROJECT_ROOT).parts
)


@pytest.mark.parametrize(
    ("path", "name"), [(path, node.name) for path, node in TYPEDDICTS], ids=[node.name for _, node in TYPEDDICTS]
)
def test_typeddicts_live_in_internals_folders(path: Path, name: str) -> None:
    """A TypedDict lives in an entity sub-folder of an `internals` package, never in `internals` itself."""
    assert INTERNALS in path.relative_to(PROJECT_ROOT).parts, f"{name} of {relative(path)} is outside `internals`"
    assert path.parent.name != INTERNALS, f"{name} of {relative(path)} is not in an entity sub-folder of `internals`"


def test_typeddict_names_are_unique() -> None:
    owners: Dict[str, List[str]] = defaultdict(list)
    for path, node in TYPEDDICTS:
        owners[node.name].append(relative(path))

    assert {name: paths for name, paths in owners.items() if len(paths) > 1} == {}


def test_typeddicts_sharing_attributes_inherit() -> None:
    """A TypedDict holding every attribute of another one derives from it: no TypedDict repeats another's shape."""

    records = [node for path, node in TYPEDDICTS if not relative(path).startswith(OPTIONS)]
    options = [node for path, node in TYPEDDICTS if relative(path).startswith(OPTIONS)]

    assert missing_inheritance(records) + missing_inheritance(options) == []


@pytest.mark.parametrize("path", sorted({path for path, _ in TYPEDDICTS}), ids=lambda path: relative(path))
def test_typeddict_modules_keep_their_annotations(path: Path) -> None:
    """With `from __future__ import annotations`, the `NotRequired` keys would be reported as required at runtime."""
    tree = ast.parse(path.read_text(encoding="utf-8"))

    assert not any(isinstance(node, ast.ImportFrom) and node.module == "__future__" for node in tree.body), (
        f"{relative(path)} imports `from __future__ import annotations`"
    )


@pytest.mark.parametrize("path", RAW_DICT_FILES, ids=lambda path: relative(path))
def test_storage_has_no_raw_dictionaries(path: Path) -> None:
    assert raw_dicts(path.read_text(encoding="utf-8"), KEPT_DICTS.get(relative(path), set())) == []


class TestChecker:
    """The checkers themselves must catch every violation, and only those."""

    @pytest.mark.parametrize(
        "source",
        [
            "counts = {}",
            "index = {key: value for key, value in pairs}",
            "lookup = {1: 'a', 2: 'b'}",
            "lookup = {Kind.A: 1}",
            "record = {**base, 'id': 1}",
            "NAMING = {'ix': 'ix_%(table_name)s'}",
            "key = CompanyField(company='dec')",
            "copy = dict(pairs)",
        ],
    )
    def test_accepted_dictionaries(self, source: str) -> None:
        assert raw_dicts(source, {"NAMING"}) == []

    @pytest.mark.parametrize(
        ("source", "violation"),
        [
            ("key = {'company': 'dec'}", "('company')"),
            ("execute(statement, {'provider': p, 'since': day})", "('provider', 'since')"),
            ("row: Row = {'id': 1}", "('id')"),
            ("other = dict(company='dec')", "`dict(...)` of fixed keys"),
        ],
    )
    def test_rejected_dictionaries(self, source: str, violation: str) -> None:
        violations = raw_dicts(source, {"NAMING"})

        assert len(violations) == 1
        assert violation in violations[0]
        assert violations[0].startswith("line 1: ")

    def test_typeddicts_are_found_through_their_bases(self, tmp_path: Path) -> None:
        module = tmp_path / "module.py"
        module.write_text(
            "class Key(TypedDict):\n    company: str\n\n"
            "class Row(Key, total=False):\n    year: int\n\n"
            "class Model(BaseModel):\n    company: str\n"
        )

        found = typeddict_classes([module])

        assert sorted(node.name for _, node in found) == ["Key", "Row"]
        assert [declared_fields(node) for _, node in sorted(found, key=lambda item: item[1].name)] == [
            [("company", "str")],
            [("year", "NotRequired[int]")],
        ]

    def test_a_wider_typeddict_must_derive_from_a_narrower_one(self) -> None:
        nodes = [
            node
            for node in ast.parse(
                "class Key(TypedDict):\n    company: str\n\n"
                "class Row(Key):\n    year: int\n\n"
                "class Copy(TypedDict):\n    company: str\n    year: int\n\n"
                "class Other(TypedDict):\n    company: str\n    month: int\n"
            ).body
            if isinstance(node, ast.ClassDef)
        ]

        assert sorted(missing_inheritance(nodes)) == [
            "Copy holds every attribute of Key but does not derive from it",
            "Copy holds every attribute of Row but does not derive from it",
            "Other holds every attribute of Key but does not derive from it",
            "Row holds every attribute of Copy but does not derive from it",
        ]
