from __future__ import annotations

import ast
import re
from pathlib import Path
from typing import List, Set

import pytest

SRC_DIR = Path(__file__).parents[3] / "src"
REPOSITORY_DIR = SRC_DIR / "storage" / "repositories"
REPOSITORY_FILES = sorted(REPOSITORY_DIR.rglob("*.py"))
SQL_WORDS = re.compile(
    r"\b(SELECT|INSERT INTO|UPDATE|DELETE FROM|WITH|SET LOCAL|FROM|WHERE|JOIN|GROUP BY|ORDER BY|RETURNING|"
    r"ON CONFLICT|VALUES|LIMIT|UNION ALL|CROSS JOIN LATERAL)\b"
)
SQL_CALLS = {"text", "literal_column"}


def docstrings(function: ast.AST) -> Set[int]:
    """Get the node ids of a function's docstring (its first statement when it is a string)."""
    body = getattr(function, "body", [])
    first = body[0] if body else None
    return {id(first.value)} if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) else set()


def literal_text(node: ast.AST) -> str:
    """Get the literal text of a string or an f-string (its constant parts)."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        return "".join(
            part.value for part in node.values if isinstance(part, ast.Constant) and isinstance(part.value, str)
        )
    return ""


def sql_in_functions(source: str) -> List[str]:
    """Get the SQL written inside functions: SQL text in a string, or a literal handed to `text`/`literal_column`."""
    found: List[str] = []
    for function in ast.walk(ast.parse(source)):
        if not isinstance(function, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        skipped = docstrings(function)
        for node in ast.walk(function):
            if id(node) in skipped:
                continue
            if isinstance(node, ast.Call) and getattr(node.func, "id", getattr(node.func, "attr", "")) in SQL_CALLS:
                argument = node.args[0] if node.args else None
                if argument is not None and isinstance(argument, (ast.Constant, ast.JoinedStr, ast.BinOp)):
                    found.append(f"line {node.lineno}: {function.name} hands a literal to {ast.unparse(node.func)}")
            text = literal_text(node)
            if text and SQL_WORDS.search(text):
                found.append(f"line {node.lineno}: {function.name} writes SQL ({text.strip()[:50]!r})")
    return sorted(set(found))


def test_every_repository_module_is_checked() -> None:
    assert len(REPOSITORY_FILES) >= 40


@pytest.mark.parametrize("path", REPOSITORY_FILES, ids=lambda path: str(path.relative_to(SRC_DIR)))
def test_repositories_declare_their_sql_as_class_attributes(path: Path) -> None:
    assert sql_in_functions(path.read_text(encoding="utf-8")) == []


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("class A:\n    SQL = 'SELECT 1'\n    def run(self):\n        return text(self.SQL)", []),
        ("def run():\n    '''Select the rows FROM the table.'''\n    return 1", []),
        ("def run():\n    return text('SELECT 1')", ["line 2: run hands a literal to text", "line 2: run writes SQL"]),
        ("def run(table):\n    return f'DELETE FROM {table}'", ["line 2: run writes SQL"]),
        ("def run():\n    return literal_column(\"'UTC'\")", ["line 2: run hands a literal to literal_column"]),
        ("def run():\n    logger.info('%d rows written.', 3)", []),
    ],
)
def test_the_checker_finds_the_sql_written_in_functions(source: str, expected: List[str]) -> None:
    found = sql_in_functions(source)

    assert [entry.split(" (")[0] for entry in found] == expected
