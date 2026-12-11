"""The Staff pages for results and for running a mailbox now. Another Staff member's data is a 404."""

import re
from datetime import UTC, datetime
from typing import Annotated

from litestar import Controller, Request, Response, get, post
from litestar.exceptions import NotFoundException
from litestar.params import Parameter
from litestar.response import Template
from service_kit.auth.guards import require
from service_kit.paging import link, paged
from service_kit.web import app_page, page, redirect, refused, when
from ui_kit import Action, Actions, Badge, Check, Column, Stacked, Status, Table, ViewTab

from app.auth import current_actor
from app.evidence import highlights, quotes
from app.failures import explain
from app.pipeline.jobs import KIND_TRACK
from app.pipeline.models import PipelineResult
from app.pipeline.repository import ResultRepository
from app.pipeline.versions import comparison, history_table, task_table
from app.pipeline.findings import attention, observed, signal_quotes
from app.money import money, tokens
from app.promptspec import OBSERVATIONS
from app.pipeline.service import BACKFILL_DAYS, backfill_since
from app.runstate import KIND_BACKFILL, KIND_EMAIL, KIND_MAILBOX, in_progress, live_state
from app.runview import run_view, subtitle_for
from app.scope import own_mailboxes
from app.sentiment import TONES

USE = "use_results"


def results(request: Request) -> ResultRepository:
    return request.app.state.result_repository


async def my_result(request: Request, result_id: str):
    """The result and its mailbox, or a 404 when it is not this person's."""
    row = await results(request).get(PipelineResult, result_id)
    mailboxes = {m.uuid: m for m in await own_mailboxes(request)}
    if row is None or row.mailbox_id not in mailboxes:
        raise NotFoundException()
    return row, mailboxes[row.mailbox_id]


def nothing_to_list(row: PipelineResult, mailbox) -> str:
    """Why a result's page shows no observation: never a bare "none" for what was not looked for or not kept."""
    quotes_found = observed(row)
    if not mailbox.track_loops:
        return "Turn on Track open loops and clients on the mailbox to keep what emails tell about clients."
    if quotes_found is None:
        return "Not analyzed for this. Use Analyze again to look."
    if quotes_found:
        return "Noticed, but not kept: this sender is never answered or could not be placed with a client."
    return "Nothing noticed in this email."


async def owned_mailbox(request: Request, mailbox_id: str):
    try:
        return await request.app.state.mailbox_service.get_for_staff(await current_actor(request), mailbox_id)
    except LookupError:
        raise NotFoundException() from None


def sentiment_badge(row: PipelineResult):
    if row.status == "failed":
        return Badge("Failed", "danger")
    return Badge(row.sentiment_label or "—", TONES.get(row.sentiment_label, "neutral"))


def category_badge(row: PipelineResult):
    return Badge(row.category, "neutral") if row.category else "—"


def delete_action(row: PipelineResult, busy: bool = False) -> Action:
    return Action("Delete", "la-trash", post=f"/results/{row.uuid}/delete", target="body", disabled=busy,
                  confirm="Delete this email's results? The email stays in your mailbox and is analyzed again "
                          "at its next run.")


def result_actions(row: PipelineResult, busy: bool = False) -> list[Action]:
    actions = [Action("Open", "la-envelope-open", href=f"/results/{row.uuid}")]
    if row.run_id:
        actions.append(Action("View pipeline run", "la-eye", get=f"/runs/{row.run_id}"))
    if row.direction != "out":  # a sent reply is read once, as it goes out
        actions.append(Action("Analyze again", "la-redo", post=f"/results/{row.uuid}/reanalyze", panel=True))
    return [*actions, delete_action(row, busy)]


# What each status icon says when pointed at.
SAID = {"waiting": "Waiting its turn", "running": "Being analyzed", "stuck": "Stuck: no progress for 5 minutes",
        "done": "Analyzed", "failed": "Failed"}


def status_of(state: str, reason: str = "") -> Status:
    return Status(state, f"{SAID[state]}: {reason}" if reason else SAID[state])


def saved_status(row: PipelineResult) -> Status:
    return status_of("failed", explain(row.failure_code)) if row.status == "failed" else status_of("done")


async def live_emails(request: Request, mailbox_ids: set[str]) -> dict[tuple[str, str], dict]:
    """The emails of runs in progress, by (mailbox, message id), each from the run that touched it last."""
    now, found = datetime.now(UTC), {}
    for run_id, meta, items in await request.app.state.run_store.live((await current_actor(request)).name):
        if meta.get("mailbox_id") not in mailbox_ids:
            continue
        for message_id, item in items.items():
            key = (meta["mailbox_id"], message_id)
            if key not in found or item["at"] > found[key]["at"]:
                found[key] = item | {"run_id": run_id,
                                     "now": live_state(item, meta.get("at") or meta["started_at"], now)}
    return found


def newer(item: dict | None, row: PipelineResult) -> bool:
    """Whether a run has been at this email since its result was saved."""
    saved = row.created_at if row.created_at.tzinfo else row.created_at.replace(tzinfo=UTC)
    return item is not None and datetime.fromisoformat(item["at"]) > saved


def live_row(mailbox_id: str, item: dict, name: str) -> dict:
    """An email with no saved result yet: nothing to open or delete, only its run to follow."""
    sender = f"Sent · {item['sender']}" if item["direction"] == "out" else item["sender"]
    return {"select": Check("ids", "", f"Select {item['subject']}", disabled=True),
            "status": status_of(item["now"], item.get("reason", "")), "subject": Stacked(item["subject"], sender),
            "mailbox": name, "sentiment": "—", "category": "—", "received": "—",
            "detail": Actions([Action("View pipeline run", "la-eye", get=f"/runs/{item['run_id']}")])}


def result_table(rows: list[PipelineResult], names: dict[str, str], busy: bool = False,
                 live: dict[tuple[str, str], dict] | None = None, unsaved: list[dict] = ()) -> Table:
    live = live or {}
    out = [*unsaved] + [{"status": status_of(item["now"], item.get("reason", ""))
                         if newer(item := live.get((row.mailbox_id, row.message_id)), row) else saved_status(row),
            "select": Check("ids", row.uuid, f"Select {row.subject or '(no subject)'}", disabled=busy), "subject": Stacked(row.subject or "(no subject)", f"Sent · {row.sender}" if row.direction == "out" else row.sender), "mailbox": names.get(row.mailbox_id, ""),
            "sentiment": sentiment_badge(row), "category": category_badge(row), "received": when(row.received_at),
            "detail": Actions(result_actions(row, busy))}
           for row in rows]
    return Table("results", [Column("select", "", select_all=True), Column("status", "Status"), Column("subject", "Email"), Column("mailbox", "Mailbox"), Column("sentiment", "Sentiment"),
                             Column("category", "Category"), Column("received", "Date"), Column("detail", "")],
                 out, "No emails analyzed yet. Add a rule to a mailbox and press Run now.")


# What the Results page can show: the query value -> (name, hint, icon).
SHOWN = {"": ("All", "Received and sent", "la-envelope"), "in": ("Received", "What arrived", "la-inbox"),
         "out": ("Sent", "What you sent", "la-paper-plane")}


async def open_runs(request: Request, rows: list, *, kind: str = KIND_MAILBOX, target: str = "") -> Response | Template:
    """Start a tracked run for each mailbox (or show the one already going) and answer with the side panel."""
    store, queue = request.app.state.run_store, request.app.state.queue
    mailboxes, views = request.app.state.mailbox_service, []
    for row in rows:
        whole = kind in (KIND_MAILBOX, KIND_BACKFILL)  # a run that takes the mailbox, not one email
        if kind == KIND_MAILBOX and in_progress(row.last_status, row.last_run_at) and row.last_run_id:
            views.append(run_view(row.last_run_id, row.name, subtitle_for(kind)))  # already going: just show it
            continue
        run_id = await store.create(owner=row.owner_username, mailbox_id=row.uuid, mailbox_name=row.name, kind=kind,
                                    target=target)
        try:
            await queue.enqueue(KIND_TRACK, run_id)
        except Exception:  # noqa: BLE001 - the queue being down is told to the person, not raised
            await store.delete(run_id)
            return refused(request, "The job queue is not available. Try again in a moment.")
        if whole:
            await mailboxes.mark_queued(row, run_id)
        views.append(run_view(run_id, row.name, subtitle_for(kind, target)))
    response = page(request, "run_panel.html", runs=views)
    response.headers["HX-Trigger"] = "refresh-list"  # the page behind shows the paused buttons
    return response


class ResultsController(Controller):
    path = ""
    guards = [require(USE, "results")]

    @get("/results")
    async def index(self, request: Request, page_number: Annotated[int, Parameter(query="page")] = 1,
                    show: str = "", run: str = "") -> Template:
        opened = run if re.fullmatch(r"[0-9a-f]{32}", run) else ""  # the run's own page says whose it is
        show = show if show in SHOWN else ""
        mailboxes = await own_mailboxes(request)
        owned = [m.uuid for m in mailboxes]
        rows = await results(request).for_mailboxes(owned, show)
        shown, pages = paged(rows, page_number, link("/results", show=show))
        tabs = [ViewTab(*named, link("/results", show=key), key == show) for key, named in SHOWN.items()]
        anything = bool(rows) or bool(show and await results(request).for_mailboxes(owned))  # what Clear all takes
        running = any(in_progress(m.last_status, m.last_run_at) for m in mailboxes)
        names = {m.uuid: m.name for m in mailboxes}
        live = await live_emails(request, set(names))
        saved = {(row.mailbox_id, row.message_id) for row in rows}
        if show:  # an email saved under the other view is not unsaved
            saved |= {(row.mailbox_id, row.message_id) for row in await results(request).for_mailboxes(owned)}
        unsaved = [live_row(key[0], item, names[key[0]]) for key, item in live.items()
                   if key not in saved and item["direction"] == (show or item["direction"])]
        moving = running or any(item["now"] in ("waiting", "running") for item in live.values())
        return app_page(request, "results.html", "/results", title="Results",
                        result_table=result_table(shown, names, running, live, unsaved if pages.current == 1 else []),
                        pages=pages, refresh=link("/results", show=show, page=page_number), running=running,
                        polling=moving, any_results=anything,
                        tabs=tabs, opened=opened)

    @get("/results/{result_id:str}")
    async def detail(self, request: Request, result_id: str) -> Template:
        row, mailbox = await my_result(request, result_id)
        history = await results(request).history(row.mailbox_id, row.message_id)
        current = next((other for other in history if not other.superseded), row)
        evidence = highlights(row.body, quotes(row.sentiment_evidence), quotes(row.category_evidence),
                              signal_quotes(row))
        return app_page(request, "result.html", "/results", title=row.subject or "Email", row=row,
                        mailbox=mailbox, received=when(row.received_at), evidence=evidence,
                        analyzed=bool(row.body or row.summary), current=current, cost=money(row.cost),
                        input_tokens=tokens(row.input_tokens), output_tokens=tokens(row.output_tokens),
                        task_table=task_table(row), history_table=history_table(history, row), runs=len(history),
                        attention=attention(row),
                        observations=await request.app.state.observation_service.for_email(row.mailbox_id,
                                                                                          row.message_id),
                        observation_note=nothing_to_list(row, mailbox),
                        observation_names={kind: name for kind, (name, _) in OBSERVATIONS.items()},
                        busy=in_progress(mailbox.last_status, mailbox.last_run_at))

    @get("/results/{result_id:str}/compare")
    async def compare(self, request: Request, result_id: str,
                      other_id: Annotated[str, Parameter(query="with")]) -> Template:
        row, _ = await my_result(request, result_id)
        other, _ = await my_result(request, other_id)
        if (other.mailbox_id, other.message_id) != (row.mailbox_id, row.message_id):
            raise NotFoundException()
        older, newer = sorted((row, other), key=lambda r: r.created_at)
        return app_page(request, "result_compare.html", "/results", title="Compare analyses", row=newer,
                        comparison_table=comparison(older, newer))

    @post("/mailboxes/{mailbox_id:str}/run", status_code=200)
    async def run_now(self, request: Request, mailbox_id: str) -> Response | Template:
        row = await owned_mailbox(request, mailbox_id)
        if not row.is_active:
            return refused(request, "This mailbox is disabled.")
        return await open_runs(request, [row])

    @get("/mailboxes/{mailbox_id:str}/backfill")
    async def backfill_offer(self, request: Request, mailbox_id: str) -> Template:
        """What looking back would analyze, before anything is spent."""
        row = await owned_mailbox(request, mailbox_id)
        waiting = await results(request).unobserved(row.uuid, backfill_since())
        return page(request, "backfill_panel.html", mailbox=row, count=len(waiting), days=BACKFILL_DAYS)

    @post("/mailboxes/{mailbox_id:str}/backfill", status_code=200)
    async def backfill(self, request: Request, mailbox_id: str) -> Response | Template:
        row = await owned_mailbox(request, mailbox_id)
        if not row.is_active:
            return refused(request, "This mailbox is disabled.")
        if not row.track_loops:
            return refused(request, "Turn on Track open loops and clients first.")
        if in_progress(row.last_status, row.last_run_at):
            return refused(request, "A run of this mailbox is already going. Look back when it has finished.")
        if not await results(request).unobserved(row.uuid, backfill_since()):
            return refused(request, "There is nothing to look back at.")
        return await open_runs(request, [row], kind=KIND_BACKFILL)

    @post("/results/analyze", status_code=200)
    async def analyze_now(self, request: Request) -> Response | Template:
        rows = [row for row in await own_mailboxes(request) if row.is_active]
        if not rows:
            return refused(request, "You have no active mailbox to analyze.")
        return await open_runs(request, rows)

    @post("/results/{result_id:str}/reanalyze", status_code=200)
    async def reanalyze(self, request: Request, result_id: str) -> Response | Template:
        result = await results(request).get(PipelineResult, result_id)
        mailboxes = {m.uuid: m for m in await own_mailboxes(request)}
        if result is None or result.mailbox_id not in mailboxes:
            raise NotFoundException()
        if result.direction == "out":
            return refused(request, "A reply you sent is read once, when it goes out.")
        row = mailboxes[result.mailbox_id]
        if not row.is_active:
            return refused(request, "This mailbox is disabled.")
        return await open_runs(request, [row], kind=KIND_EMAIL, target=result.message_id)

    @post("/results/{result_id:str}/delete", status_code=200)
    async def delete_one(self, request: Request, result_id: str) -> Response | Template:
        return await self._delete(request, [result_id])

    @post("/results/delete", status_code=200)
    async def delete_selected(self, request: Request) -> Response | Template:
        ids = [str(value) for value in (await request.form()).getall("ids", [])]
        if not ids:
            return refused(request, "Tick the emails to delete first.")
        return await self._delete(request, ids)

    @post("/results/clear", status_code=200)
    async def clear(self, request: Request) -> Response | Template:
        return await self._delete(request, None)

    @staticmethod
    async def _delete(request: Request, result_ids: list[str] | None) -> Response | Template:
        """These results' emails, or with None all of them. One that is not this person's stops the whole request."""
        if result_ids is None:
            emails, mailboxes = None, await own_mailboxes(request)
        else:
            found = [await my_result(request, result_id) for result_id in result_ids]
            emails = {(row.mailbox_id, row.message_id) for row, _ in found}
            mailboxes = list({mailbox.uuid: mailbox for _, mailbox in found}.values())
        if any(in_progress(m.last_status, m.last_run_at) for m in mailboxes):
            return refused(request, "A mailbox is being analyzed. Delete when the run has finished.")
        actor = await current_actor(request)
        await request.app.state.clearing.clear(actor.name, [m.uuid for m in mailboxes], emails)
        return redirect("/results")

    @get("/mailboxes/{mailbox_id:str}/run-status")
    async def run_status(self, request: Request, mailbox_id: str) -> Template:
        row = await owned_mailbox(request, mailbox_id)
        return page(request, "run_status.html", status=row.last_status or "Not run yet", at=when(row.last_run_at))
