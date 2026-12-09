"""How a run is drawn: where each box sits. Shared by the pages that open a run's panel."""

from dataclasses import dataclass

from ui_kit import GraphEdge, GraphNode, PipelineGraph

from app.runstate import NODES

POSITIONS = {"connect": (10, 16), "fetch": (250, 16), "filter": (490, 16), "dedupe": (730, 16),
             "read": (10, 190), "sentiment": (250, 170), "classify": (250, 275), "store": (490, 190)}
EDGES = (("connect", "fetch"), ("fetch", "filter"), ("filter", "dedupe"), ("dedupe", "read"),
         ("read", "sentiment"), ("read", "classify"), ("sentiment", "store"), ("classify", "store"))


@dataclass(frozen=True)
class RunView:
    title: str
    subtitle: str
    graph: PipelineGraph


def run_view(run_id: str, title: str, subtitle: str = "") -> RunView:
    """Every box starts waiting; the run's own events colour them as they are replayed to the page."""
    nodes = [GraphNode(key, label, *POSITIONS[key]) for key, label in NODES]
    graph = PipelineGraph(f"run-{run_id}", nodes, [GraphEdge(a, b) for a, b in EDGES], f"/runs/{run_id}/stream")
    return RunView(title, subtitle, graph)


def subtitle_for(kind: str, target: str = "") -> str:
    return "Re-analysis of one email" if kind == "email" else "Mailbox run"
