"""What the pipeline and delivery panels are filled with, and the tabs that hold them."""

from datetime import UTC, datetime, timedelta

from app.dashboards.facts import Client, Item, Milestone, Opportunity, Overview, ESCALATION
from app.dashboards.page import dashboard_of
from tests.conftest import STAFF_PASSWORD, get, sign_in
from tests.dashboards.test_web import world  # noqa: F401  (fixture)

NOW = datetime(2026, 12, 10, 7, tzinfo=UTC)


def opportunity(client, stage, sale_type="upsell", days=3):
    return Opportunity(client, ("m",), "Cloud", stage, sale_type, NOW - timedelta(days=90),
                       last_seen=NOW - timedelta(days=days))


def panels(view, overview):
    return {p.kind: p for p in dashboard_of(view, overview, NOW, "/results")["panels"]}


def test_every_opportunity_flows_from_its_kind_to_its_stage_and_outcome():
    flow = panels("business", Overview(opportunities=[
        opportunity("a", "identified"), opportunity("b", "proposal_sent", "renewal"), opportunity("c", "won", ""),
        opportunity("d", "lost")]))["flow"]
    assert sorted(f.path for f in flow.flows) == [
        ("Not stated", "Closed", "Won"), ("Renewal", "Proposal sent", "Still open"),
        ("Upsell", "Closed", "Lost"), ("Upsell", "Identified", "Still open")]
    assert {n.name for n in flow.nodes()} >= {"Closed", "Still open", "Won", "Lost"}


def test_momentum_holds_the_open_ones_by_days_since_the_last_sign():
    chart = panels("business", Overview(opportunities=[opportunity("a", "followed_up", days=21),
                                                       opportunity("b", "won")], quiet_after=10))["momentum"]
    assert [(b.label, b.lane, b.days) for b in chart.bubbles] == [("a", "Followed up", 21)]
    assert chart.quiet_after == 10


def test_the_health_map_draws_the_lowest_scores_and_says_what_it_left_out():
    clients = [Client(f"c{i:02}", ("m",), i, "At risk") for i in range(35)] + [Client("new", ("m",), None, "")]
    chart = panels("delivery", Overview(clients=clients, items=[Item(ESCALATION, "c03", ("m",), "x", NOW)]))["health"]
    assert [d.score for d in chart.dots] == list(range(30)) and chart.dots[3].weight == 1
    assert "30 lowest of 35" in chart.note and "1 without a score" in chart.note


def test_the_runway_puts_late_clients_first_and_places_each_by_its_date():
    chart = panels("delivery", Overview(milestones=[
        Milestone("calm", ("m",), "call", "2026-12-12", "due"),
        Milestone("late", ("m",), "report", "2026-12-01", "overdue"),
        Milestone("odd", ("m",), "soon", "next week", "due")]))["runway"]
    assert chart.rows == ["late", "calm"] and [m.offset for m in chart.marks] == [-9, 2]


def test_the_message_scale_halves_to_a_whole_number():
    chart = dashboard_of("leadership", Overview(traffic=[("2026-12", 1)]), NOW, "/results")["charts"][1]
    assert (chart.top_label, chart.middle_label) == ("2", "1")


def test_staff_move_between_three_tabs_of_their_own_mail(web, world):  # noqa: F811
    sign_in(web, "alice", STAFF_PASSWORD)
    overview = get(web, "/").text
    assert "?view=business" in overview and "?view=delivery" in overview and "Client health" in overview
    assert "Total spend" in overview
    pipeline = get(web, "/?view=business").text
    assert "Opportunity flow" in pipeline and "Momentum" in pipeline and "Open loops" in pipeline
    assert "Total spend" not in pipeline and "Cloud" in pipeline
    delivery = get(web, "/?view=delivery").text
    assert "Client health map" in delivery and "Delivery timeline" in delivery
    assert "report by Monday" in delivery and "acme.com" in delivery
    assert get(web, "/?view=nonsense").text.count("Total spend") == overview.count("Total spend")


def test_the_shared_dashboards_have_the_same_panels(web, world):  # noqa: F811
    sign_in(web, "mia", STAFF_PASSWORD)
    assert "Opportunity flow" in get(web, "/insights/dashboard?view=business").text
    assert "Delivery timeline" in get(web, "/insights/dashboard?view=delivery").text
