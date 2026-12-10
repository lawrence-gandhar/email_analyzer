"""How a stored result says what made it, and how two analyses of one email are set side by side."""

import json

from service_kit.web import when
from ui_kit import Action, Actions, Badge, Column, Stacked, Table

from app.money import money, tokens
from app.pipeline.findings import attention
from app.pipeline.models import PipelineResult
from app.promptspec import TASKS, TITLES

NOT_RECORDED = "Not recorded"


def made(row: PipelineResult) -> dict:
    """The stored prompt versions by task. A damaged or missing value gives none rather than failing the page."""
    try:
        found = json.loads(row.prompts or "{}")
        tasks = found.get("tasks", {})
        return tasks if all(isinstance(task, dict) for task in tasks.values()) else {}
    except (ValueError, AttributeError):
        return {}


def prompt_labels(row: PipelineResult) -> str:
    tasks = made(row)
    return ", ".join(f"{TITLES[task]}: {tasks[task].get('label', '?')}" for task in TASKS if task in tasks) or NOT_RECORDED


def token_pair(row: PipelineResult) -> str:
    if row.input_tokens is None:
        return tokens(None)
    return f"{row.input_tokens:,} in, {row.output_tokens:,} out"


def task_table(row: PipelineResult) -> Table:
    tasks = made(row)
    rows = [{"task": TITLES[task], "prompt": tasks[task].get("label", "?"),
             "input": tokens(tasks[task].get("input_tokens")), "output": tokens(tasks[task].get("output_tokens"))}
            for task in TASKS if task in tasks]
    return Table("result-prompts", [Column("task", "Step"), Column("prompt", "Prompt version"),
                                    Column("input", "Input tokens"), Column("output", "Output tokens")],
                 rows, "This result was stored before prompts and tokens were recorded.")


def history_table(history: list[PipelineResult], shown: PipelineResult) -> Table:
    rows = []
    for row in history:
        actions = []
        if row.uuid != shown.uuid:
            older, newer = sorted((row, shown), key=lambda r: r.created_at)
            actions = [Action("Open", "la-envelope-open", href=f"/results/{row.uuid}"),
                       Action("Compare with this one", "la-columns",
                              href=f"/results/{older.uuid}/compare?with={newer.uuid}")]
        state = "Shown" if row.uuid == shown.uuid else ""
        rows.append({"when": Stacked(when(row.created_at), state or ("Earlier" if row.superseded else "Current")),
                     "model": row.model_version or row.model or NOT_RECORDED, "prompts": prompt_labels(row),
                     "tokens": token_pair(row), "cost": money(row.cost), "actions": Actions(actions)})
    return Table("history", [Column("when", "Analyzed"), Column("model", "Model"), Column("prompts", "Prompts"),
                             Column("tokens", "Tokens"), Column("cost", "Cost"), Column("actions", "")], rows)


def _facts(row: PipelineResult) -> list[tuple[str, str]]:
    tasks = made(row)
    prompts = [(f"{TITLES[task]} prompt",
                f"{tasks[task].get('label', '?')} ({tasks[task].get('hash', '')[:8]})" if task in tasks else NOT_RECORDED)
               for task in TASKS]
    score = "—" if row.sentiment_score is None else f"{row.sentiment_score:.2f}"
    confidence = "—" if row.confidence is None else f"{row.confidence * 100:.0f}%"
    return [("Analyzed", when(row.created_at)), ("Model", row.model or NOT_RECORDED),
            ("Model version", row.model_version or NOT_RECORDED), *prompts,
            ("Tokens", token_pair(row)), ("Cost", money(row.cost)), ("Status", row.status),
            ("Sentiment", row.sentiment_label or "—"), ("Score", score), ("Sentiment reason", row.sentiment_reason or "—"),
            ("Category", row.category or "—"), ("Confidence", confidence), ("Category reason", row.category_reason or "—"),
            ("Summary", row.summary or "—"), ("Frustration", _found(row)[0]), ("To act on", _found(row)[1])]


def _found(row: PipelineResult) -> tuple[str, str]:
    found = attention(row)
    if not found:
        return "none", "—"
    items = "; ".join(f"{label}: “{quote}”" for label, _, quote, _ in found.items)
    return found.frustration or "none", items or "—"


def comparison(older: PipelineResult, newer: PipelineResult) -> Table:
    rows = [{"field": name, "older": left, "newer": right,
             "differs": Badge("Differs", "warning") if left != right and name != "Analyzed" else ""}
            for (name, left), (_, right) in zip(_facts(older), _facts(newer), strict=True)]
    return Table("comparison", [Column("field", ""), Column("older", "Earlier analysis"),
                                Column("newer", "Later analysis"), Column("differs", "")], rows)
