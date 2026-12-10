"""Communication figures. Staff see their own; Management sees every person and team whose mailboxes it may read,
and each view is written to the audit log."""

from datetime import UTC, datetime

from litestar import Controller, Request, get
from litestar.response import Template
from service_kit.auth.guards import require
from service_kit.web import app_page

from app.auth import current_actor
from app.scope import own_mailboxes, visible_mailboxes
from app.team.metrics import Person, figures, together
from app.team.page import CAUTION, table

PATH = "/team"
INSIGHT_PATH = "/insights/team"
EMPTY = "No tracked mailbox to count from yet."


async def people_of(request: Request, mailboxes: list) -> tuple[list[tuple[str, str, Person]], datetime]:
    """(display name, team, what they did) for the owners of these mailboxes, by name."""
    known = await request.app.state.staff_service.people()
    found = await request.app.state.communication([m for m in mailboxes if m.track_loops])
    named = [(*known.get(person.username, (person.username, "")), person) for person in found]
    return sorted(named, key=lambda row: row[0].casefold()), datetime.now(UTC)


def page(request: Request, path: str, people: list, now: datetime, **extra) -> Template:
    teams: dict[str, list[Person]] = {}
    for _, team, person in people:
        if team:
            teams.setdefault(team, []).append(person)
    team_rows = [(team, f"{len(members)} people" if len(members) != 1 else "1 person", together(members, now))
                 for team, members in sorted(teams.items())]
    return app_page(request, "team.html", path, title="Communication", caution=CAUTION,
                    person_table=table("people", [(name, team, figures(person, now)) for name, team, person in people],
                                       EMPTY),
                    team_table=table("teams", team_rows, "Nobody here is in a team.") if extra["logged"] else None,
                    **extra)


class TeamController(Controller):
    path = PATH
    guards = [require("use_loops", "team")]

    @get()
    async def index(self, request: Request) -> Template:
        people, now = await people_of(request, await own_mailboxes(request))
        return page(request, PATH, people, now, logged=False, left_out=0)


class TeamInsightController(Controller):
    path = INSIGHT_PATH
    guards = [require("use_insights", "insights")]

    @get()
    async def index(self, request: Request) -> Template:
        actor = await current_actor(request)
        await request.app.state.audit.record(actor.name, "insight.team_viewed", "team", "success", {})
        people, now = await people_of(request, await visible_mailboxes(request))
        return page(request, INSIGHT_PATH, people, now, logged=True,
                    left_out=await request.app.state.mailbox_service.left_out(actor))
