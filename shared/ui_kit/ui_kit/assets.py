import hashlib
from functools import lru_cache
from pathlib import Path

PACKAGE_DIR = Path(__file__).parent
COMPONENT_DIR = PACKAGE_DIR / "components"
TOKEN_DIR = PACKAGE_DIR / "tokens"
TEMPLATE_DIR = COMPONENT_DIR


@lru_cache
def content_version(*folders: Path) -> str:
    """A short fingerprint of the kit's styles and scripts. It goes in their addresses: a browser keeps a file it
    has already seen, and would show new pages with old styles."""
    digest = hashlib.sha256()
    for folder in folders or (TOKEN_DIR, COMPONENT_DIR):
        for path in sorted([*folder.rglob("*.css"), *folder.rglob("*.js")]):
            digest.update(path.name.encode())
            digest.update(path.read_bytes())
    return digest.hexdigest()[:10]


def _addresses(paths: list[str]) -> list[str]:
    return [f"{path}?v={content_version()}" for path in paths]


def component_stylesheets() -> list[str]:
    """Paths below /static, shared variables first, then one file per component."""
    components = sorted(path.relative_to(COMPONENT_DIR).as_posix() for path in COMPONENT_DIR.glob("*/*.css"))
    return _addresses(["tokens/tokens.css", *(f"components/{path}" for path in components)])


def component_scripts() -> list[str]:
    """Paths below /static, one per component that needs behaviour."""
    return _addresses(sorted(f"components/{path.relative_to(COMPONENT_DIR).as_posix()}"
                             for path in COMPONENT_DIR.glob("*/*.js")))
