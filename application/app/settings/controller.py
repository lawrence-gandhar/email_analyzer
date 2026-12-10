"""The Admin's Settings page."""

from ai_kit.errors import Rejected
from litestar import Controller, Request, Response, get, post
from litestar.response import Template
from service_kit.auth.guards import require
from service_kit.web import FormData, app_page, page, redirect
from ui_kit import Field

from app.schedule import FREQUENCIES
from app.settings.service import SettingsService

PATH = "/settings"
MANAGE = "manage_settings"


def service(request: Request) -> SettingsService:
    return request.app.state.settings_service


def form_fields(data: dict[str, str], errors: dict[str, str] | None = None, key_unreadable: bool = False) -> list[Field]:
    errors = errors or {}
    key_help = ("The stored key can no longer be read. Enter it again." if key_unreadable else
                "Stored encrypted and never shown again. Leave empty to keep the current key.")
    return [
        Field("llm_url", "Gateway endpoint", value=data.get("llm_url", ""),
              placeholder="https://gateway.example.com/v1/chat/completions",
              error=errors.get("llm_url", ""), help="The complete chat endpoint of an OpenAI-compatible server, used exactly as written."),
        Field("llm_key", "Gateway key", "password", error=errors.get("llm_key", ""), autocomplete="new-password",
              help=(f"Current: {data['llm_key']}. " if data.get("llm_key") else "") + key_help),
        Field("llm_model", "Model", value=data.get("llm_model", ""), error=errors.get("llm_model", "")),
        Field("max_concurrency", "Emails analyzed at the same time", "number", value=data.get("max_concurrency", ""),
              required=True, error=errors.get("max_concurrency", "")),
        Field("categories", "Categories", value=data.get("categories", ""), required=True,
              error=errors.get("categories", ""), help="Comma separated. The classifier answers with one of them."),
        Field("services", "Our services", value=data.get("services", ""), error=errors.get("services", ""),
              placeholder="Cloud hosting, Cyber security",
              help="Comma separated. The AI names competitors' and clients' interest by these. Others are marked "
                   "as unlisted. Leave empty to let it use its own names."),
        Field("own_domains", "Our email domains", value=data.get("own_domains", ""),
              error=errors.get("own_domains", ""), placeholder="example.com, example.co.uk",
              help="Comma separated. Mail among these is internal. Each mailbox's own domain counts already."),
        Field("reply_hours", "Reply target (hours)", "number", value=data.get("reply_hours", ""),
              error=errors.get("reply_hours", ""),
              help="Client health counts the share of our replies sent within this, weekends included. Empty means 24."),
        Field("healthy_at", "Healthy from (score)", "number", value=data.get("healthy_at", ""),
              error=errors.get("healthy_at", ""), help="A client health score this high is Healthy. Empty means 80."),
        Field("attention_at", "Needs attention from (score)", "number", value=data.get("attention_at", ""),
              error=errors.get("attention_at", ""), help="Below this a client is At risk. Empty means 60."),
        Field("leak_days", "Days before an opportunity counts as leaked", "number", value=data.get("leak_days", ""),
              error=errors.get("leak_days", ""),
              help="With no follow-up, or a proposal unanswered, for longer than this. Empty means 14."),
        Field("briefing_frequency", "Briefing", "select", value=data.get("briefing_frequency", "daily"),
              options=tuple(FREQUENCIES.items()), error=errors.get("briefing_frequency", "")),
        Field("briefing_hour", "Briefing hour (0 to 23)", "number", value=data.get("briefing_hour", ""),
              error=errors.get("briefing_hour", ""), help="Empty means 7."),
        Field("briefing_timezone", "Briefing time zone", value=data.get("briefing_timezone", ""),
              error=errors.get("briefing_timezone", ""), placeholder="Asia/Kolkata", help="Empty means UTC."),
        Field("price_input", "Price per 1 million input tokens (USD)", value=data.get("price_input", ""),
              error=errors.get("price_input", ""), placeholder="0.15",
              help="Used to cost each analysis from now on. Both prices are needed; results already stored keep theirs."),
        Field("price_output", "Price per 1 million output tokens (USD)", value=data.get("price_output", ""),
              error=errors.get("price_output", ""), placeholder="0.60"),
        Field("narrative_limit", "Monthly spend limit for narratives (USD)", value=data.get("narrative_limit", ""),
              error=errors.get("narrative_limit", ""), placeholder="10",
              help="Once this month's narratives have cost this much, no more are written. Needs both prices. "
                   "Empty means no limit; 0 switches narratives off."),
    ]


def summary(fields: list[Field], data: dict[str, str], key_unreadable: bool) -> list[tuple[str, str]]:
    """What the page shows while the form is closed: each setting's label and its current value."""
    shown = {"llm_key": "Cannot be read. Edit the settings and enter it again." if key_unreadable else data.get("llm_key")}
    shown["briefing_frequency"] = FREQUENCIES.get(data.get("briefing_frequency", ""))
    return [(field.label, shown.get(field.name, data.get(field.name)) or "Not set") for field in fields]


class SettingsController(Controller):
    path = PATH
    guards = [require(MANAGE, "settings")]

    @get()
    async def index(self, request: Request) -> Template:
        data, unreadable = await service(request).draft()
        fields = form_fields(data, None, unreadable)
        return app_page(request, "settings.html", PATH, title="Settings", fields=fields,
                        summary=summary(fields, data, unreadable))

    @post(status_code=200)
    async def save(self, request: Request, data: FormData) -> Response | Template:
        try:
            await service(request).save(request.session["user"], data)
        except Rejected as refusal:
            return page(request, "settings_form.html", fields=form_fields(data | {"llm_key": ""}, refusal.errors))
        return redirect(PATH)
