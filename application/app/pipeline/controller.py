"""The Staff pages for results and for running a mailbox now. Another Staff member's data is a 404."""

from ai_kit.jobs import JobQueue
from typing import Annotated

from litestar import Controller, Request, Response, get, post
from litestar.exceptions import NotFoundException
from litestar.params import Parameter
from litestar.response import Template
from service_kit.auth.guards import require
from service_kit.paging import paged
from service_kit.web import app_page, page, redirect, refused, when
from ui_kit import Badge, Column, Stacked, Table

from app.auth import current_actor
from app.pipeline.jobs import KIND
from app.pipeline.models import PipelineResult
from app.pipeline.repository import ResultRepository
from app.runstate import in_progress

USE = "use_results"
TONES = {"positive": "success", "neutral": "neutral", "negative": "danger"}


def results(request: Request) -> ResultRepository:
    return request.app.state.result_repository


async def my_mailboxes(request: Request):
    return await request.app.state.mailbox_service.list_for_staff(await current_actor(request))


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


def result_table(rows: list[PipelineResult], names: dict[str, str]) -> Table:
    out = [{"subject": Stacked(row.subject or "(no subject)", row.sender), "mailbox": names.get(row.mailbox_id, ""),
            "sentiment": sentiment_badge(row), "category": category_badge(row), "received": when(row.received_at),
            "detail": Badge("Open", "neutral", href=f"/results/{row.uuid}")}
           for row in rows]
    return Table("results", [Column("subject", "Email"), Column("mailbox", "Mailbox"), Column("sentiment", "Sentiment"),
                             Column("category", "Category"), Column("received", "Received"), Column("detail", "")],
                 out, "No emails analyzed yet. Add a rule to a mailbox and press Run now.")


class ResultsController(Controller):
    path = ""
    guards = [require(USE, "results")]

    @get("/results")
    async def index(self, request: Request, page_number: Annotated[int, Parameter(query="page")] = 1) -> Template:
        mailboxes = await my_mailboxes(request)
        rows = await results(request).for_mailboxes([m.uuid for m in mailboxes])
        shown, pages = paged(rows, page_number, "/results")
        return app_page(request, "results.html", "/results", title="Results",
                        result_table=result_table(shown, {m.uuid: m.name for m in mailboxes}), pages=pages)

    @get("/results/{result_id:str}")
    async def detail(self, request: Request, result_id: str) -> Template:
        row = await results(request).get(PipelineResult, result_id)
        mailboxes = {m.uuid: m for m in await my_mailboxes(request)}
        if row is None or row.mailbox_id not in mailboxes:
            raise NotFoundException()
        return app_page(request, "result.html", "/results", title=row.subject or "Email", row=row,
                        mailbox=mailboxes[row.mailbox_id], received=when(row.received_at))

    @post("/mailboxes/{mailbox_id:str}/run", status_code=200)
    async def run_now(self, request: Request, mailbox_id: str) -> Response | Template:
        row = await owned_mailbox(request, mailbox_id)
        if not row.is_active:
            return refused(request, "This mailbox is disabled.")
        if in_progress(row.last_status, row.last_run_at):
            return refused(request, "This mailbox is already running.")
        queue: JobQueue = request.app.state.queue
        try:
            await queue.enqueue(KIND, row.uuid)
        except Exception:  # noqa: BLE001 - the queue being down is told to the person, not raised
            return refused(request, "The job queue is not available. Try again in a moment.")
        await request.app.state.mailbox_service.mark_queued(row)
        return redirect("/mailboxes")  # the list shows the paused button and refreshes itself until the run ends

    @get("/mailboxes/{mailbox_id:str}/run-status")
    async def run_status(self, request: Request, mailbox_id: str) -> Template:
        row = await owned_mailbox(request, mailbox_id)
        return page(request, "run_status.html", status=row.last_status or "Not run yet", at=when(row.last_run_at))
