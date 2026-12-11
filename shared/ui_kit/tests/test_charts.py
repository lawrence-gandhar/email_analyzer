"""The geometry of the charts, and that each draws, says when it is empty and offers its figures as a table."""

import pytest
from jinja2 import Environment, FileSystemLoader

from ui_kit import (TEMPLATE_DIR, Bubble, ChartPoint, ColumnChart, DonutChart, Dot, Flow, FlowChart, HealthMap, Mark,
                    MomentumChart, Runway, Slice)


def draw(chart) -> str:
    env = Environment(loader=FileSystemLoader(TEMPLATE_DIR), autoescape=True)
    macro = {"donut": "donut_chart", "flow": "flow_chart", "health": "health_map", "momentum": "momentum_chart",
             "runway": "delivery_runway", "columns": "column_chart"}[chart.kind]
    return env.from_string(f'{{% from "{macro}/{macro}.html" import {macro} %}}{{{{ {macro}(data) }}}}').render(
        data=chart)


def donut(*values):
    return DonutChart("Health", [Slice(f"s{i}", v, "success") for i, v in enumerate(values)], "clients", "None yet.")


def test_a_ring_shares_its_circle_among_the_slices_that_have_something():
    arcs = donut(3, 0, 1).arcs()
    assert [a.slice.label for a in arcs] == ["s0", "s2"] and donut(3, 0, 1).total == 4
    assert arcs[0].length == pytest.approx(3 * arcs[1].length + 2 * 3, abs=0.2)  # each loses one gap of 3
    assert len(donut(5).arcs()) == 1 and donut(5).arcs()[0].rest < 0.1  # alone it is a closed ring


def test_an_area_runs_along_the_points_and_closes_on_the_baseline():
    chart = ColumnChart("Spend", [ChartPoint("a", 1, "1"), ChartPoint("b", 2, "2")], 2, "2", "1", style="area")
    area = chart.area()
    assert area.line.startswith("M") and area.line.count("L") == 1
    assert area.shape.endswith("Z") and f",{chart.baseline}" in area.shape and area.last_y == chart.headroom
    assert 'class="ui-chart__line"' in draw(chart) and "ui-chart__bar" not in draw(chart)


def flow(*flows):
    return FlowChart("Flow", ("From", "To"), (("a", "b"), ("won", "lost")), list(flows), "No opportunity yet.")


def test_a_flow_gives_each_name_a_block_as_tall_as_what_passes_through_it():
    chart = flow(Flow(("a", "won"), 3, "series-1"), Flow(("b", "lost"), 1, "series-2"))
    nodes = {n.name: n for n in chart.nodes()}
    assert set(nodes) == {"a", "b", "won", "lost"} and nodes["a"].value == 3
    assert nodes["a"].height == pytest.approx(3 * nodes["b"].height, abs=0.2) and nodes["a"].y < nodes["b"].y
    assert len(chart.ribbons()) == 2 and all(r.path.endswith("Z") for r in chart.ribbons())
    assert "No opportunity yet." in draw(flow())


def test_a_healthier_client_sits_nearer_the_middle():
    chart = HealthMap("Map", [Dot("Acme Ltd", 90, "success", 0), Dot("bolt.com", 10, "danger", 9)], "None.")
    good, bad = chart.placed()
    middle = chart.size / 2

    def out(p):
        return ((p.x - middle) ** 2 + (p.y - middle) ** 2) ** 0.5
    assert out(good) < out(bad) <= middle and good.radius < bad.radius
    assert (good.initials, bad.initials) == ("AL", "BO")


def test_momentum_marks_where_a_chance_has_gone_quiet():
    chart = MomentumChart("Momentum", ("Identified", "Followed up"),
                          [Bubble("Followed up", 0, "acme", "series-1"), Bubble("Identified", 40, "bolt", "warning")],
                          14, "Nothing open.")
    fresh, old = chart.placed()
    assert fresh.x < chart.quiet_x < old.x <= chart.width and fresh.y > old.y and chart.span == 40


def test_a_runway_keeps_what_is_late_in_view_and_drops_what_is_far_ahead():
    marks = [Mark("acme", -90, "overdue", "report"), Mark("acme", 3, "due", "call"), Mark("acme", 200, "due", "far")]
    chart = Runway("Runway", marks, [(0, "Today")], "Nothing dated.")
    assert chart.rows == ["acme"] and [p.mark.text for p in chart.placed()] == ["report", "call"]
    assert chart.placed()[0].x == chart.x_of(-chart.back)


def test_a_ring_lists_its_numbers_beside_it_so_it_needs_no_second_table():
    html = draw(donut(1, 2))
    assert "s0<strong>1</strong>" in html and "s1<strong>2</strong>" in html and 'style="' not in html


@pytest.mark.parametrize("chart", [flow(Flow(("a", "won"), 1, "series-1")),
                                   HealthMap("Map", [Dot("<b>x</b>", 50, "warning", 1)], "None."),
                                   MomentumChart("M", ("L",), [Bubble("L", 1, "<b>x</b>", "series-1")], 14, "None."),
                                   Runway("R", [Mark("<b>x</b>", 1, "done", "t")], [(0, "Today")], "None.")])
def test_each_draws_without_inline_styles_and_offers_its_figures(chart):
    html = draw(chart)
    assert "<svg" in html and "Show the figures" in html and 'style="' not in html and "<b>x</b>" not in html


def test_a_donut_with_nothing_in_it_still_draws_its_ring():
    chart = DonutChart("Client health", [Slice("Healthy", 0, "success")], "clients", "No client has a score.")
    env = Environment(loader=FileSystemLoader(str(TEMPLATE_DIR)), autoescape=True)
    html = env.from_string('{% from "donut_chart/donut_chart.html" import donut_chart %}{{ donut_chart(c) }}'
                           ).render(c=chart)
    assert "ui-donut__track" in html and "No client has a score." in html
