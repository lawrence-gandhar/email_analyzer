from pathlib import Path

PACKAGE_DIR = Path(__file__).parent
COMPONENT_DIR = PACKAGE_DIR / "components"
TOKEN_DIR = PACKAGE_DIR / "tokens"
TEMPLATE_DIR = COMPONENT_DIR


def component_stylesheets() -> list[str]:
    """Paths below /static, shared variables first, then one file per component."""
    components = sorted(path.relative_to(COMPONENT_DIR).as_posix() for path in COMPONENT_DIR.glob("*/*.css"))
    return ["tokens/tokens.css", *(f"components/{path}" for path in components)]


def component_scripts() -> list[str]:
    """Paths below /static, one per component that needs behaviour."""
    return sorted(f"components/{path.relative_to(COMPONENT_DIR).as_posix()}" for path in COMPONENT_DIR.glob("*/*.js"))
