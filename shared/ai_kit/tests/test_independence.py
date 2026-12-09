import ast
from pathlib import Path

PACKAGE = Path(__file__).parent.parent / "ai_kit"


def test_the_package_never_imports_the_application():
    for path in PACKAGE.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text())):
            names = [node.module or ""] if isinstance(node, ast.ImportFrom) else (
                [alias.name for alias in node.names] if isinstance(node, ast.Import) else [])
            assert not [n for n in names if n == "app" or n.startswith("app.")], path
