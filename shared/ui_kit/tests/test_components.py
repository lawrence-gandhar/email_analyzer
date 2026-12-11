import re

import pytest
from jinja2 import Environment, FileSystemLoader

from ui_kit.assets import content_version
from ui_kit import (
    Check,
    COMPONENT_DIR, TEMPLATE_DIR, Action, Actions, Badge, Column, Field, NavItem, Page, Stacked, Step, Table, Tile,
    Brand, Badge, Badges, AnswerReview, CopyText, Countdown, QuizQuestion, PickList, PickRow, QuestionCard, BatchProgress, CompareCell, CompareColumn, CompareLine, CompareMatrix, ProgressCard, ChartPoint, ColumnChart, component_scripts, component_stylesheets,
)

NAMES = ["filter_bar", "content_tree", "block_content", "block_editor", "layout", "sidebar", "topbar", "table", "pagination", "offcanvas", "tile", "modal",
         "form_field", "toast", "empty_state", "auth_card",
         "button", "badge", "card", "page_header", "connection_route",
         "form_section", "form_actions", "search", "page_grid",
         "cv_document", "file_upload", "match_row", "badge_list", "pick_list", "job_progress", "section", "profile_section", "question_review", "copy_field", "quiz_question", "countdown", "answer_review", "batch_status", "verdict_badge", "compare_matrix", "compare_bar", "progress_card", "timeline", "bar_list", "progress", "pipeline_graph", "email_highlight", "column_chart",
         "theme_switch", "donut_chart", "flow_chart", "health_map", "momentum_chart", "delivery_runway", "figures", "stat_band", "view_tabs"]


def render(source: str, **data) -> str:
    env = Environment(loader=FileSystemLoader(TEMPLATE_DIR), autoescape=True)
    env.globals.update(component_stylesheets=component_stylesheets, component_scripts=component_scripts,
                       content_version=content_version)
    return env.from_string(source).render(**data)


@pytest.mark.parametrize("name", NAMES)
def test_component_has_its_own_template_and_css(name):
    assert (COMPONENT_DIR / name / f"{name}.html").is_file()
    assert (COMPONENT_DIR / name / f"{name}.css").is_file()


def use(name: str) -> str:
    return f'{{% from "{name}/{name}.html" import {name} %}}'


def test_table_renders_injected_rows():
    table = Table("t1", [Column("name", "Name")], [{"name": "Alpha"}, {"name": "Beta"}])
    html = render(use("table") + "{{ table(data) }}", data=table)
    assert "Name" in html and "Alpha" in html and "Beta" in html


def test_a_table_cell_can_hold_several_badges():
    rows = [{"tags": Badges([Badge("Python"), Badge("<b>SQL</b>", "success")])}, {"tags": Badges([], "None yet")}]
    html = render(use("table") + "{{ table(data) }}", data=Table("t1", [Column("tags", "Tags")], rows))
    assert html.count('class="ui-badge ') == 2 and "ui-badge--success" in html and "ui-badge-list" in html
    assert "&lt;b&gt;SQL" in html and "None yet" in html


def test_pick_list_posts_the_ticked_values():
    data = PickList("p", "/go", [PickRow("a1", "<b>cv</b>", "detail", [Badge("Python")])], "Go", all_button="All")
    html = render(use("pick_list") + "{{ pick_list(d) }}", d=data)
    assert 'hx-post="/go"' in html and 'name="ids" value="a1"' in html and 'name="all" value="1"' in html
    assert "&lt;b&gt;cv" in html and "Python" in html


def test_pagination_keeps_an_existing_query():
    html = render(use("pagination") + "{{ pagination(p) }}", p=Page(1, 2, "/r?q=a", "cvs"))
    assert 'href="/r?q=a&amp;cvs=2"' in html


def test_a_badge_can_be_a_link():
    html = render(use("badge") + "{{ badge(b) }}", b=Badge("+2 more", href="/people/x"))
    assert '<a class="ui-badge ui-badge--neutral" href="/people/x">+2 more</a>' in html


def test_empty_table_shows_empty_state():
    html = render(use("table") + "{{ table(data) }}", data=Table("t1", [Column("name", "Name")], [], "Nothing yet"))
    assert "Nothing yet" in html and "<table" not in html


def test_injected_markup_is_shown_as_text():
    attack = "<script>alert(1)</script>"
    table = Table("t1", [Column("name", attack)], [{"name": attack}])
    html = render(use("table") + use("tile") + "{{ table(data) }}{{ tile(t) }}", data=table, t=Tile(attack, attack))
    assert "<script>" not in html and "&lt;script&gt;" in html


def test_password_field_never_renders_a_value():
    html = render(use("form_field") + "{{ form_field(f) }}", f=Field("pw", "Password", "password", "leak-me"))
    assert "leak-me" not in html and 'type="password"' in html


def test_pagination_links_and_bounds():
    html = render(use("pagination") + "{{ pagination(p) }}", p=Page(1, 3, "/runs"))
    assert "/runs?page=2" in html and "page=0" not in html


def test_offcanvas_and_modal_accept_injected_body():
    source = use("offcanvas") + use("modal") + (
        '{% call offcanvas("side", "Details") %}Panel body{% endcall %}'
        '{% call modal("dialog", "Confirm") %}Dialog body{% endcall %}'
    )
    html = render(source)
    assert 'id="side"' in html and "Panel body" in html and 'id="dialog"' in html and "Dialog body" in html


def test_layout_links_each_stylesheet_and_nothing_external():
    html = render('{% extends "layout/layout.html" %}{% block content %}Body{% endblock %}',
                  title="Home", nav=[NavItem("Home", "/", "la-home", True)], actor_name="admin", csrf_token="tok",
                  brand=Brand("Product A", "Sub", "la-star"))
    assert "Body" in html and "<title>Home | Product A</title>" in html and "Product A" in html
    for script in component_scripts():
        assert f'src="/static/{script}"' in html
    for sheet in component_stylesheets():
        assert f'href="/static/{sheet}"' in html
    assert len(component_stylesheets()) == len(NAMES) + 1  # plus tokens
    assert not re.search(r'(href|src)="(https?:)?//', html)


def test_table_renders_badges_two_line_cells_and_actions():
    row = {"name": Stacked("HR", "db:5432"), "state": Badge("Healthy", "success"),
           "do": Actions([Action("Edit", "la-pen", get="/c/1/edit"), Action("Test", "la-bolt", post="/c/1/test")])}
    table = Table("t", [Column("name", "Name"), Column("state", "Status"), Column("do", "")], [row])
    html = render(use("table") + "{{ table(data) }}", data=table)
    assert "db:5432" in html and "ui-badge--success" in html
    assert 'hx-get="/c/1/edit"' in html and 'hx-post="/c/1/test"' in html and 'aria-label="Edit"' in html


def test_table_link_actions_open_in_a_new_tab_only_when_asked():
    row = {"do": Actions([Action("Open", "la-link", href="https://example.org/a", new_tab=True),
                          Action("Other", "la-link", href="https://example.org/b"), Action("Edit", "la-pen", href="/x")])}
    html = render(use("table") + "{{ table(data) }}", data=Table("t", [Column("do", "")], [row]))
    assert html.count('target="_blank" rel="noopener noreferrer"') == 1
    assert 'href="https://example.org/a" target="_blank"' in html and 'href="https://example.org/b" title' in html


def test_file_field_offers_accept_only_when_set():
    with_accept = render(use("form_field") + "{{ form_field(f) }}", f=Field("file", "PDF", "file", accept="application/pdf,.pdf"))
    without = render(use("form_field") + "{{ form_field(f) }}", f=Field("file", "PDF", "file"))
    assert 'accept="application/pdf,.pdf"' in with_accept and "accept=" not in without


def test_select_and_error_in_form_field():
    field = Field("tls", "Encryption", "select", "b", options=(("a", "A"), ("b", "B")), error="Pick one")
    html = render(use("form_field") + "{{ form_field(f) }}", f=field)
    assert 'value="b" selected' in html and "Pick one" in html and "is-invalid" in html


def test_route_marks_each_step():
    steps = [Step("network", "Network", "passed"), Step("login", "Login", "failed")]
    html = render(use("connection_route") + '{{ connection_route("Resume screener", "db:5432", steps, "No") }}', steps=steps)
    assert 'data-step="login" data-state="failed"' in html and "db:5432" in html


def test_page_link_colour_does_not_override_link_buttons():
    css = (COMPONENT_DIR / "layout" / "layout.css").read_text()
    # :where keeps the rule weak, so component link styles such as the menu still win.
    assert ".ui-layout a:where(:not(.btn)) {" in css


def test_link_and_confirm_actions():
    row = {"do": Actions([Action("Open", "la-eye", href="/x"), Action("Delete", "la-trash", post="/x/delete", confirm="Sure?")])}
    html = render(use("table") + "{{ table(data) }}", data=Table("t", [Column("do", "")], [row]))
    assert 'href="/x"' in html and 'hx-confirm="Sure?"' in html


def test_sidebar_shows_each_group_heading_once():
    items = [NavItem("Home", "/", "la-home"), NavItem("A", "/a", "la-star", group="First"),
             NavItem("B", "/b", "la-star", group="First"), NavItem("C", "/c", "la-star", group="Second")]
    html = render(use("sidebar") + '{{ sidebar(items, brand) }}', items=items, brand=Brand("P"))
    assert html.count(">First<") == 1 and html.count(">Second<") == 1 and html.count("ui-sidebar__group") == 2


def _menu(*active):
    """Home, a three-page dropdown called Academy, then Z; `active` lists the hrefs that are current."""
    hrefs = ("/a", "/b", "/c")
    return [NavItem("Home", "/", "la-home"),
            *[NavItem(h[1:].upper(), h, "la-star", h in active, "Academy", "la-graduation-cap") for h in hrefs],
            NavItem("Z", "/z", "la-star")]


def _sidebar(items):
    return render(use("sidebar") + "{{ sidebar(items, brand) }}", items=items, brand=Brand("P"))


def test_sidebar_dropdown_wraps_its_items_in_one_details():
    html = _sidebar(_menu())
    assert html.count("<details") == 1 and html.count("<summary") == 1
    assert html.count(">Academy<") == 1 and "ui-sidebar__group" not in html
    inside = html.split("<details", 1)[1].split("</details>", 1)[0]
    assert all(f'href="{h}"' in inside for h in ("/a", "/b", "/c"))
    assert 'href="/"' not in inside and 'href="/z"' not in inside
    assert 'href="/"' in html.split("<details", 1)[0] and 'href="/z"' in html.split("</details>", 1)[1]


@pytest.mark.parametrize("current", ["/a", "/b", "/c"])
def test_sidebar_dropdown_is_open_when_any_child_is_active(current):
    opening = _sidebar(_menu(current)).split("<details", 1)[1].split(">", 1)[0]
    assert "open" in opening


def test_sidebar_dropdown_is_closed_when_no_child_is_active():
    assert "open" not in _sidebar(_menu()).split("<details", 1)[1].split(">", 1)[0]


def test_sidebar_two_adjacent_dropdowns_get_separate_details():
    items = [NavItem("A", "/a", "la-star", False, "One", "la-x"), NavItem("B", "/b", "la-star", True, "Two", "la-y")]
    html = _sidebar(items)
    assert html.count("<details") == 2 and html.count("</details>") == 2
    first = html.split("<details")[1]
    assert "open" not in first.split(">", 1)[0] and "open" in html.split("<details")[2].split(">", 1)[0]


def test_sidebar_escapes_dropdown_text():
    html = _sidebar([NavItem("<i>x</i>", "/a", "la-star", False, "<b>y</b>", "la-x")])
    assert "<b>y</b>" not in html and "&lt;b&gt;y&lt;/b&gt;" in html and "&lt;i&gt;x&lt;/i&gt;" in html


def test_profile_section_shows_rows_badges_and_actions():
    rows = [{"primary": "Python", "secondary": "5 years", "lines": ["<b>line</b>"], "badge": Badge("From BA", "warning"),
             "actions": Actions([Action("Hide", "la-eye-slash", post="/x", target="#r")])}]
    html = render(use("profile_section") + '{{ profile_section("Skills", rows, "/add") }}', rows=rows)
    for text in ("Skills", "Python", "5 years", "From BA", 'hx-post="/x"', 'hx-get="/add"', "&lt;b&gt;line"):
        assert text in html
    assert "Nothing listed" in render(use("profile_section") + '{{ profile_section("Skills", []) }}')


def test_match_table_shows_every_verdict_and_cv():
    def verdict(name, value):
        return {"criterion": name, "kind": "must", "verdict": value, "quote": f"<i>{name}</i>"}

    verdicts = [verdict("A", "met"), verdict("B", "partial"), verdict("C", "not_met"), verdict("D", "not_checked")]
    cv = {"resume_id": "r1", "filename": "asha.pdf", "score": 8, "unchecked": 1, "recommended": True,
          "verdicts": verdicts}
    candidate = {"person_id": "p1", "name": "Asha", "score": 9, "unchecked": 1, "verdicts": verdicts, "cvs": [cv]}
    source = '{% from "match_row/match_row.html" import match_table %}{% call(p, cv) match_table([c], 1) %}do {{ p.person_id }} {{ cv.resume_id }}{% endcall %}'
    html = render(source, c=candidate)
    for text in ('id="match-p1"', 'id="cv-r1"', "Asha", "Combined", "provisional", "asha.pdf", "Recommended",
                 "✓", "Met", "~", "Partial", "✗", "Not met", "?", "Not checked", "do p1 r1", "ui-dot--success", "ui-dot--warning", "ui-dot--danger", "ui-dot--neutral", "/people/p1", "&lt;i&gt;A"):
        assert text in html
    assert "match_row/match_row.js" in " ".join(component_scripts())


def test_pick_list_rows_can_start_ticked_and_carry_hidden_values():
    data = PickList("p", "/go", [PickRow("a", "One", checked=True), PickRow("b", "Two")], "Save",
                    hidden=[("shown", "a"), ("shown", "<b>")])
    html = render(use("pick_list") + "{{ pick_list(d) }}", d=data)
    assert re.search(r'name="ids" value="a"\s+checked', html)
    assert not re.search(r'name="ids" value="b"\s+checked', html)
    assert '<input type="hidden" name="shown" value="a">' in html and 'value="&lt;b&gt;"' in html


def test_a_question_card_marks_only_the_correct_option_and_escapes_text():
    card = QuestionCard("q1", "<b>What?</b>", ["first", "second", "third", "fourth"], 1, "Python · 1 mark",
                        "a quote", "guide.pdf", "the whole passage", Badge("Draft", "warning"),
                        Actions([Action("Approve", "la-check", post="/a", target="#r")]))
    html = render(use("question_review") + "{{ question_review(card) }}", card=card)
    assert "&lt;b&gt;What?" in html and html.count("Correct") == 1
    assert re.search(r"ui-question__option--correct[^<]*(<[^>]+>[^<]*)*?second", html)
    for shown in ("a quote", "guide.pdf", "<details", "the whole passage", "Draft", 'hx-post="/a"', "Python · 1 mark"):
        assert shown in html


def test_a_copy_field_shows_its_value_as_text_with_a_button():
    html = render(use("copy_field") + "{{ copy_field(c) }}", c=CopyText('"><script>x</script>'))
    assert "<script>" not in html and "&lt;script&gt;" in html
    assert "readonly" in html and "data-copy" in html and ">Copy<" in html


def test_a_table_cell_can_hold_a_value_to_copy():
    table = Table("t1", [Column("link", "Link")], [{"link": CopyText("https://tests.example/t/1")}])
    html = render(use("table") + "{{ table(data) }}", data=table)
    assert 'value="https://tests.example/t/1"' in html and "data-copy" in html


def test_a_quiz_question_shows_text_safely_and_marks_only_the_choice():
    data = QuizQuestion("q1", 2, "<b>Which?</b>", "1 mark", ["<i>a</i>", "b", "c", "d"], 1, "/t/answers")
    html = render(use("quiz_question") + "{{ quiz_question(q) }}", q=data)
    assert "<b>Which" not in html and "&lt;i&gt;a" in html and "1 mark" in html
    assert html.count('type="radio" class="form-check-input" name="q_q1"') == 4 and html.count(" checked") == 1
    assert 'value="1" checked' in html and 'hx-post="/t/answers"' in html and 'hx-trigger="click"' in html
    assert 'hx-params="question,option"' in html and 'role="status"' in html
    assert html.count('hx-request=\'{"timeout": 8000}\'') == 4


def test_a_countdown_shows_the_time_left_and_submits_its_form():
    html = render(use("countdown") + "{{ countdown(c) }}", c=Countdown(605, "quiz"))
    assert 'data-seconds="605"' in html and "10:05" in html and 'form="quiz"' in html and "data-confirm=" in html
    assert "data-sync" not in html
    synced = render(use("countdown") + "{{ countdown(c) }}", c=Countdown(5, "quiz", "/t/time"))
    assert 'data-sync="/t/time"' in synced


def test_an_answer_review_tags_the_chosen_and_correct_options():
    html = render(use("answer_review") + "{{ answer_review(a) }}",
                  a=AnswerReview(1, "<b>Which?</b>", ["<i>a</i>", "b", "c", "d"], 1, 2, "0 of 1 mark"))
    assert "<b>Which" not in html and "&lt;i&gt;a" in html and "0 of 1 mark" in html
    assert html.count("ui-answer__tag--chosen") == 1 and html.count("ui-answer__tag--correct") == 1
    assert "Not answered" not in html
    unanswered = render(use("answer_review") + "{{ answer_review(a) }}",
                        a=AnswerReview(1, "Q", ["a", "b", "c", "d"], None, 0, "0 of 1 mark"))
    assert "Not answered" in unanswered and "ui-answer__tag--chosen" not in unanswered


def batch(**changes) -> BatchProgress:
    data = dict(label="Analyzing 4 CVs", done=2, failed=1, total=4, batch_id="b1", back="/people", running=True,
                can_pause=True, can_resume=False, can_retry=False)
    return BatchProgress(**{**data, **changes})


def test_a_running_batch_shows_counts_and_only_the_pause_button():
    html = render(use("batch_status") + "{{ batch_status(b) }}", b=batch())
    assert "Analyzing 4 CVs" in html and "2 done" in html and "1 failed" in html and "1 waiting" in html
    assert 'hx-post="/batches/b1/pause"' in html and "/resume" not in html and "/retry" not in html
    assert "hx-vals" in html and "/people" in html and "<progress" in html


def test_a_paused_batch_offers_resume_and_no_spinner():
    html = render(use("batch_status") + "{{ batch_status(b) }}",
                  b=batch(label="Paused", running=False, can_pause=False, can_resume=True))
    assert 'hx-post="/batches/b1/resume"' in html and "/pause" not in html and "spinner" not in html


def test_a_finished_batch_with_failures_offers_retry_failed():
    html = render(use("batch_status") + "{{ batch_status(b) }}",
                  b=batch(label="Finished with failures", done=3, failed=1, running=False, can_pause=False,
                          can_retry=True))
    assert 'hx-post="/batches/b1/retry"' in html and "0 waiting" in html and "Retry failed" in html


def test_a_batch_label_is_escaped():
    html = render(use("batch_status") + "{{ batch_status(b) }}", b=batch(label="<b>x</b>"))
    assert "&lt;b&gt;x" in html


def test_a_verdict_badge_has_its_mark_word_and_tone():
    html = render(use("verdict_badge") + '{{ verdict_badge("partial") }}{{ verdict_badge("met", "<i>x</i>") }}')
    assert "ui-badge--warning" in html and "~ Partial" in html and "ui-badge--success" in html
    assert "✓ &lt;i&gt;x&lt;/i&gt;" in html and 'title="Met"' in html


def matrix() -> CompareMatrix:
    return CompareMatrix(
        columns=[CompareColumn("Asha <b>", "/people/a", ["Combined 8 / 10", "2 met"]),
                 CompareColumn("Ben", "/people/b", ["Combined 5 / 10"])],
        lines=[CompareLine("Builds APIs", "must", [CompareCell("met", "Built <APIs>"), CompareCell("not_met")]),
               CompareLine("Mentors", "nice", [CompareCell("not_checked"), CompareCell("partial", "Coached")])],
        only_this=[["Builds APIs"], []], nobody=["Leads people"])


def test_a_compare_matrix_has_a_column_per_person_and_a_row_per_criterion():
    html = render(use("compare_matrix") + "{{ compare_matrix(m) }}", m=matrix())
    assert html.count("<th scope=\"col\"") == 3 and html.count("<tr>") >= 3
    assert "Asha &lt;b&gt;" in html and "Combined 8 / 10" in html and 'href="/people/a"' in html
    assert "(nice to have)" in html and "✓ Met" in html and "? Not checked" in html and "✗ Not met" in html


def test_a_quote_is_inside_its_cell_and_escaped():
    html = render(use("compare_matrix") + "{{ compare_matrix(m) }}", m=matrix())
    assert html.count("<details") == 2 and "Built &lt;APIs&gt;" in html and "Coached" in html


def test_the_summary_lines_name_what_only_one_meets_and_what_nobody_meets():
    html = render(use("compare_matrix") + "{{ compare_matrix(m) }}", m=matrix())
    assert "Only this candidate meets" in html and "Builds APIs" in html and "—" in html
    assert "No one in this group meets" in html and "Leads people" in html


def test_the_compare_bar_starts_disabled_and_submits_the_ticked_people():
    html = render(use("compare_bar") + '{{ compare_bar("/requirements/r1/compare") }}')
    assert 'id="compare-form"' in html and 'method="get"' in html and 'action="/requirements/r1/compare"' in html
    assert "disabled" in html and "Compare selected" in html


TABLE = use("match_row").replace("import match_row", "import match_table")


def test_a_match_table_can_offer_a_tick_box_to_compare():
    from types import SimpleNamespace
    candidate = SimpleNamespace(person_id="p1", name="Asha", score=8, unchecked=0, verdicts=[], cvs=[])
    html = render(TABLE + "{% call(p, cv) match_table([c], 1, pick=True) %}{% endcall %}", c=candidate)
    assert 'type="checkbox"' in html and 'form="compare-form"' in html and 'name="people" value="p1"' in html
    plain = render(TABLE + "{% call(p, cv) match_table([c], 1) %}{% endcall %}", c=candidate)
    assert "checkbox" not in plain


def test_a_batch_lists_what_its_cvs_are_doing_and_how_many_are_not_listed():
    from ui_kit import Badge, Column, Table

    table = Table("batch-activity", [Column("cv", "CV"), Column("state", "State")],
                  [{"cv": "<b>Ann</b>", "state": Badge("Working", "warning")}])
    html = render(use("batch_status") + "{{ batch_status(b) }}", b=batch(activity=table, more=3))
    assert "ui-batch__activity" in html and "Working" in html and "&lt;b&gt;Ann" in html
    assert "+3 more not listed" in html
    assert "ui-batch__activity" not in render(use("batch_status") + "{{ batch_status(b) }}", b=batch())


def test_a_progress_card_shows_the_figures_and_a_trend_line_and_escapes_text():
    card = ProgressCard("<b>Python</b>", 3, "7.5", "9.0", [50, 75, 90], "/staff/results")
    html = render(use("progress_card") + "{{ progress_card(c) }}", c=card)
    assert "&lt;b&gt;Python" in html and "<b>" not in html and 'href="/staff/results"' in html
    assert "7.5" in html and "9.0" in html and "<polyline" in html
    assert card.points.count(",") == 3
    assert "<polyline" not in render(use("progress_card") + "{{ progress_card(c) }}",
                                     c=ProgressCard("x", 1, "5.0", "5.0", [50], "/r"))


def test_sidebar_scrolls_between_pinned_brand_with_a_thin_scrollbar():
    css = (COMPONENT_DIR / "sidebar" / "sidebar.css").read_text()
    tokens = (COMPONENT_DIR.parent / "tokens" / "tokens.css").read_text()
    scroll = re.search(r"\.ui-sidebar__scroll\s*\{[^}]*\}", css).group(0)
    assert "overflow-y: auto" in scroll and "min-height: 0" in scroll
    assert "scrollbar-width: thin" in scroll and "scrollbar-color" in scroll
    rules = [line for line in css.splitlines() if "scroll" in line]
    assert any("::-webkit-scrollbar" in line and "width: 4px" in line for line in rules)
    assert not re.search(r"#[0-9a-fA-F]{3,8}\b", "\n".join(rules))
    assert "var(--ui-scroll-thumb" in "\n".join(rules)
    assert "--ui-scroll-thumb:" in tokens and "--ui-scroll-thumb-hover:" in tokens
    html = (COMPONENT_DIR / "sidebar" / "sidebar.html").read_text()
    assert html.index("ui-sidebar__brand") < html.index("ui-sidebar__scroll")


def _event(**over):
    return {"when": "2026-12-01 10:00", "who": "Ana", "title": "Submitted", "detail": "", "tone": "neutral", **over}


def test_timeline_renders_each_event_with_who_when_title_and_detail():
    events = [_event(detail="Please fix\nthe intro", tone="warning"), _event(who="Bo", title="Approved", tone="success")]
    html = render(use("timeline") + "{{ timeline(e) }}", e=events)
    assert "<ol" in html and html.count("<li") == 2
    assert "Ana" in html and "Bo" in html and "2026-12-01 10:00" in html and "Approved" in html
    assert "Please fix\nthe intro" in html and "ui-timeline__item--warning" in html and "ui-timeline__item--success" in html


def test_timeline_escapes_markup_in_every_field():
    e = [_event(when="<i>w</i>", who="<b>who</b>", title="<u>t</u>", detail="<script>x</script>", tone="neutral")]
    html = render(use("timeline") + "{{ timeline(e) }}", e=e)
    for raw in ("<i>w", "<b>who", "<u>t", "<script>"):
        assert raw not in html
    assert "&lt;b&gt;who" in html and "&lt;script&gt;" in html


def test_timeline_without_events_renders_nothing():
    assert render(use("timeline") + "{{ timeline(e) }}", e=[]).strip() == ""


def test_timeline_styles_use_tokens_only():
    css = (COMPONENT_DIR / "timeline" / "timeline.css").read_text()
    assert not re.search(r"#[0-9a-fA-F]{3,8}\b", css) and "var(--ui-" in css


def test_bar_list_sizes_each_bar_against_the_largest_value():
    rows = [{"label": "Draft", "value": 4}, {"label": "Live", "value": 2, "hint": "of all"}, {"label": "Held", "value": 1}]
    html = render(use("bar_list") + '{{ bar_list(r, "Nothing yet") }}', r=rows)
    assert "style=" not in html
    assert re.findall(r'<progress[^>]*value="(\d+)" max="(\d+)"', html) == [("4", "4"), ("2", "4"), ("1", "4")]
    assert html.count("<li") == 3 and "Nothing yet" not in html and "of all" in html
    assert "Draft" in html and ">4<" in html


def test_bar_list_shows_the_empty_text_without_rows_or_with_only_zeros():
    for rows in ([], [{"label": "A", "value": 0}, {"label": "B", "value": 0}]):
        html = render(use("bar_list") + '{{ bar_list(r, "Nothing yet") }}', r=rows)
        assert "Nothing yet" in html and "<li" not in html


def test_bar_list_escapes_labels_and_hints():
    rows = [{"label": "<script>x</script>", "value": 1, "hint": "<b>h</b>"}]
    html = render(use("bar_list") + '{{ bar_list(r, "e") }}', r=rows)
    assert "<script>" not in html and "<b>h" not in html and "&lt;script&gt;" in html


def test_bar_list_styles_use_tokens_only():
    css = (COMPONENT_DIR / "bar_list" / "bar_list.css").read_text()
    assert not re.search(r"#[0-9a-fA-F]{3,8}\b", css) and "var(--ui-" in css and "progress-value" in css


def test_a_checkbox_posts_1_when_no_value_is_given_and_keeps_an_explicit_one():
    bare = render(use("form_field") + "{{ form_field(f) }}", f=Field("agree", "I agree", "checkbox"))
    given = render(use("form_field") + "{{ form_field(f) }}", f=Field("agree", "I agree", "checkbox", "yes"))
    assert 'type="checkbox"' in bare and 'value="1"' in bare and 'type="text"' not in bare
    assert 'value="yes"' in given and 'value="1"' not in given


def test_a_checkbox_field_uses_form_check_markup_and_checks_only_when_asked():
    on = render(use("form_field") + "{{ form_field(f) }}", f=Field("agree", "I <b>agree</b>", "checkbox", "1", checked=True))
    off = render(use("form_field") + "{{ form_field(f) }}", f=Field("agree", "I agree", "checkbox", "1"))
    assert 'type="checkbox"' in on and "form-check-input" in on and "form-check-label" in on and 'value="1"' in on
    assert re.search(r"<input[^>]* checked", on) and not re.search(r"<input[^>]* checked", off)
    assert on.index("<input") < on.index("form-check-label") and "<b>agree" not in on and "&lt;b&gt;agree" in on


def test_a_file_field_renders_a_file_input_with_its_error_and_help():
    html = render(use("form_field") + "{{ form_field(f) }}", f=Field("cv", "CV", "file", help="PDF only"))
    assert re.search(r'<input class="form-control"[^>]*type="file"', html) and "PDF only" in html
    bad = render(use("form_field") + "{{ form_field(f) }}", f=Field("cv", "CV", "file", error="Too big"))
    assert "Too big" in bad and "is-invalid" in bad


def test_progress_renders_value_and_max_without_inline_style_and_escapes_the_caption():
    html = render(use("progress") + '{{ progress(3, 10, c) }}', c="<i>3 of 10</i>")
    assert "style=" not in html and 'class="ui-progress"' in html
    assert re.search(r'<progress[^>]*value="3"[^>]*max="10"', html) and "<i>" not in html and "&lt;i&gt;3 of 10" in html


def test_progress_never_renders_a_zero_max_or_a_value_above_max():
    empty = render(use("progress") + '{{ progress(0, 0, "none") }}')
    assert 'max="0"' not in empty and re.search(r'value="0"[^>]*max="1"', empty)
    over = render(use("progress") + '{{ progress(12, 10, "x") }}')
    assert re.search(r'value="10"[^>]*max="10"', over)


def test_progress_styles_use_tokens_only():
    css = (COMPONENT_DIR / "progress" / "progress.css").read_text()
    assert not re.search(r"#[0-9a-fA-F]{3,8}\b", css) and "var(--ui-" in css
    assert "progress-bar" in css and "progress-value" in css and "moz-progress-bar" in css


def test_form_field_id_is_used_for_input_label_and_error_while_name_stays():
    html = render(use("form_field") + "{{ form_field(f) }}", f=Field("title", "Title", id="add-title", error="Bad"))
    assert 'id="add-title"' in html and 'for="add-title"' in html and 'id="add-title-error"' in html
    assert 'aria-describedby="add-title-error"' in html and 'name="title"' in html and 'id="title"' not in html


def test_form_field_id_defaults_to_the_name():
    html = render(use("form_field") + "{{ form_field(f) }}", f=Field("title", "Title", "textarea", error="Bad"))
    assert 'id="title"' in html and 'for="title"' in html and 'id="title-error"' in html


def test_section_shows_its_title_escaped_and_no_heading_when_the_title_is_empty():
    source = '{% from "section/section.html" import section_block %}' + '{% call section_block(title) %}BODY{% endcall %}'
    assert '<h2 class="ui-section__title">Academy</h2>' in render(source, title="Academy")
    assert "&lt;b&gt;" in render(source, title="<b>")
    empty = render(source, title="")
    assert "<h2" not in empty and "BODY" in empty and '<section class="ui-section">' in empty


def test_pipeline_graph_draws_boxes_arrows_and_follows_a_stream():
    from ui_kit import GraphEdge, GraphNode, PipelineGraph

    graph = PipelineGraph("run-1", [GraphNode("a", "<b>A</b>", 10, 16), GraphNode("b", "B", 250, 16, "running", "2 of 3"),
                                    GraphNode("c", "C", 10, 190)],
                          [GraphEdge("a", "b"), GraphEdge("b", "c")], "/runs/1/stream")
    html = render(use("pipeline_graph") + "{{ pipeline_graph(g) }}", g=graph)
    assert 'data-stream="/runs/1/stream"' in html and 'data-node="a"' in html and "ui-run__node--running" in html
    assert "&lt;b&gt;A" in html and "2 of 3" in html and html.count('class="ui-run__edge"') == 2
    assert dict(graph.paths())["a-b"] == "M160,54 H250"  # along a row
    assert dict(graph.paths())["b-c"].startswith("M325,92 V141")  # back to the left and down


def test_pipeline_graph_sits_in_a_scrollable_box_at_its_own_size():
    from ui_kit import PipelineGraph

    html = render(use("pipeline_graph") + "{{ pipeline_graph(g) }}", g=PipelineGraph("run-1", [], [], "/s"))
    assert '<div class="ui-run__graph"><svg' in html and 'width="710" height="356"' in html
    css = (COMPONENT_DIR / "pipeline_graph" / "pipeline_graph.css").read_text()
    assert 'class="ui-run__time"' in html or "ui-run__time" in css
    assert "overflow: auto" in css.split(".ui-run__graph")[1].split("}")[0]


def test_email_highlight_marks_supporting_text_and_escapes_the_email():
    from ui_kit import EmailSegment, HighlightedEmail

    email = HighlightedEmail([EmailSegment("Hi <b>you</b>, "), EmailSegment("I am furious", ("sentiment",)),
                              EmailSegment(" and want a refund", ("category", "sentiment")), EmailSegment(".")],
                             [("sentiment", "made up <i>")])
    html = render(use("email_highlight") + "{{ email_highlight(e) }}", e=email)
    assert "Hi &lt;b&gt;you&lt;/b&gt;, " in html and "<b>" not in html
    assert '<mark class="ui-hl__mark ui-hl__mark--sentiment">I am furious</mark>' in html
    assert "ui-hl__mark--category-sentiment" in html and "Not found in the email" in html and "made up &lt;i&gt;" in html
    assert "Not found" not in render(use("email_highlight") + "{{ email_highlight(e) }}", e=HighlightedEmail([EmailSegment("x")]))


def test_column_chart_draws_one_column_per_value_without_inline_styles():
    data = ColumnChart("Spend", [ChartPoint("1 May", 2, "$2.00"), ChartPoint("2 May", 0, "$0.00"),
                                 ChartPoint("<b>", 4, "$4.00")], 4, "$4.00", "$2.00")
    html = render(use("column_chart") + "{{ column_chart(d) }}", d=data)
    assert "style=" not in html and html.count('class="ui-chart__bar"') == 2 and "<b>" not in html
    assert "<title>1 May: $2.00</title>" in html and "Show the figures" in html


def test_column_chart_says_when_there_is_nothing():
    html = render(use("column_chart") + "{{ column_chart(d) }}",
                  d=ColumnChart("Spend", [ChartPoint("1 May", 0, "0")], 0, "0", "0", empty="Quiet."))
    assert "Quiet." in html and "<svg" not in html


def test_a_table_can_offer_rows_to_tick():
    html = render('{% from "table/table.html" import table %}{{ table(data) }}', data=Table(
        "things", [Column("pick", "", select_all=True)], [{"pick": Check("ids", "a1", "Select the first")}]))
    assert 'name="ids" value="a1"' in html and "ui-table__select-all" in html


def _page(**data) -> str:
    return render('{% extends "layout/layout.html" %}{% block content %}Body{% endblock %}', title="Home",
                  nav=[NavItem("Home", "/", "la-home", True)], actor_name="admin", csrf_token="tok",
                  brand=Brand("Product A", "Sub", "la-star"), **data)


class _Asked:
    def __init__(self, **cookies):
        self.cookies = cookies


@pytest.mark.parametrize("cookies, theme", [({}, "dark"), ({"theme": "light"}, "light"),
                                            ({"theme": '"><script>'}, "dark")])
def test_the_page_is_dark_unless_the_light_theme_was_chosen(cookies, theme):
    html = _page(request=_Asked(**cookies))
    assert f'<html lang="en" data-theme="{theme}" data-bs-theme="{theme}">' in html and "<script>" not in html.split("<head>")[0]


def test_the_top_bar_offers_the_other_theme():
    assert "data-theme-switch" in _page()


def test_colours_come_from_the_theme_tokens():
    # The sign-in story and the printed CV are one colour in both themes; video letterboxes are black.
    fixed = {"cv_document", "auth_card", "connection_route"}
    found = {sheet.parent.name: re.findall(r"#[0-9a-fA-F]{3,8}\b|rgba?\([^)]*\)", sheet.read_text())
             for sheet in COMPONENT_DIR.glob("*/*.css") if sheet.parent.name not in fixed}
    assert {name: [c for c in colours if c != "#000"] for name, colours in found.items()
            if any(c != "#000" for c in colours)} == {}
