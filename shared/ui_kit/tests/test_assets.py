"""A browser keeps a stylesheet it has seen, so a changed file needs a new address."""
from ui_kit import component_scripts, component_stylesheets
from ui_kit.assets import content_version


def test_every_style_and_script_address_carries_the_content_version():
    for path in [*component_stylesheets(), *component_scripts()]:
        assert path.endswith(f"?v={content_version()}")


def test_the_version_changes_when_a_file_changes(tmp_path):
    sheet = tmp_path / "card.css"
    sheet.write_text("a { color: red }")
    before = content_version(tmp_path)
    sheet.write_text("a { color: blue }")
    content_version.cache_clear()
    assert content_version(tmp_path) != before
