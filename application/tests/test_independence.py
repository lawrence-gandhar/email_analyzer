"""The kits stay independent of the application, and feature packages stay independent of each other."""

import ast
import importlib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "application" / "app"
FEATURES = ("accounts", "mailboxes", "filters", "pipeline", "settings", "notifications", "runs", "prompts", "analytics", "ledger", "loops", "insights", "observations", "health", "delivery", "opportunities", "actions", "contacts", "team", "dashboards", "narratives", "companion", "clients")
# mail_providers is the provider seam; auth is the app-wide sign-in plumbing every feature uses.
ALLOWED_APP_IMPORTS = {"mail_providers", "auth", "runstate", "runview", "promptspec", "money", "mailrules", "scope", "evidence", "insight", "sentiment", "buckets", "replies", "schedule", "clientbook", "failures"}


def imported_names(path: Path) -> list[str]:
    names: list[str] = []
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.ImportFrom):
            names.append(("." * node.level) + (node.module or ""))
        elif isinstance(node, ast.Import):
            names.extend(alias.name for alias in node.names)
    return names


@pytest.mark.parametrize("kit", ["service_kit", "ui_kit", "ai_kit"])
def test_kit_never_imports_the_application(kit):
    for path in (ROOT / "shared" / kit / kit).rglob("*.py"):
        assert not [n for n in imported_names(path) if n == "app" or n.startswith("app.")], path


@pytest.mark.parametrize("feature", FEATURES)
def test_feature_imports_only_itself_and_the_shared_app_modules(feature):
    for path in (APP / feature).rglob("*.py") if (APP / feature).exists() else []:
        for name in imported_names(path):
            if name.startswith("app."):
                package = name.split(".")[1]
                assert package == feature or package in ALLOWED_APP_IMPORTS, (path, name)


def test_the_kits_are_installed():
    for name in ("service_kit.crypto", "service_kit.auth", "ui_kit", "ai_kit.graph.fanout", "ai_kit.llm.gateway"):
        importlib.import_module(name)


@pytest.mark.parametrize("dropped", ["pdf", "vectors", "chunking", "quotes", "files"])
def test_resume_only_ai_kit_modules_are_not_ported(dropped):
    assert not (ROOT / "shared" / "ai_kit" / "ai_kit" / f"{dropped}.py").exists()
