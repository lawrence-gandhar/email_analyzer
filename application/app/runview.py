"""How a run is drawn: where each box sits. Shared by the pages that open a run's panel."""

from dataclasses import dataclass

from ui_kit import GraphEdge, GraphNode, PipelineGraph

from app.runstate import NODES

POSITIONS = {"connect": (10, 8), "fetch": (190, 8), "filter": (370, 8), "dedupe": (550, 8),
             "read": (10, 188), "sentiment": (190, 104), "classify": (190, 188), "summary": (190, 272), "signals": (190, 356),
             "store": (370, 188)}
EDGES = (("connect", "fetch"), ("fetch", "filter"), ("filter", "dedupe"), ("dedupe", "read"),
         ("read", "sentiment"), ("read", "classify"), ("read", "summary"), ("read", "signals"),
         ("sentiment", "store"), ("classify", "store"), ("summary", "store"), ("signals", "store"))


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
    names = {"email": "Re-analysis of one email", "backfill": "Looking back for observations"}
    return names.get(kind, "Mailbox run")
