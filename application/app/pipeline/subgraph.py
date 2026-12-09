"""The per-email subgraph: read, then sentiment and classification side by side."""

from ai_kit.graph.isolated import isolated
from ai_kit.llm.base import LanguageModel
from langgraph.graph import END, START, StateGraph

from app.pipeline.nodes import make_analyze_sentiment, make_classify_email, read_email
from app.pipeline.state import EmailState


def build_email_subgraph(llm: LanguageModel, categories: list[str]):
    graph = StateGraph(EmailState)
    steps = {"read_email": read_email, "analyze_sentiment": make_analyze_sentiment(llm),
             "classify_email": make_classify_email(llm, categories)}
    for name, step in steps.items():
        graph.add_node(name, isolated(step, item_key="item_id"))
    graph.add_edge(START, "read_email")
    graph.add_edge("read_email", "analyze_sentiment")
    graph.add_edge("read_email", "classify_email")
    graph.add_edge("analyze_sentiment", END)
    graph.add_edge("classify_email", END)
    return graph.compile()
