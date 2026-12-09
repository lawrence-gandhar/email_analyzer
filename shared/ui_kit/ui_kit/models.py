"""Typed data that pages inject into components."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Column:
    key: str
    label: str


@dataclass(frozen=True)
class Table:
    id: str
    columns: Sequence[Column]
    rows: Sequence[Mapping[str, object]] = field(default_factory=list)
    empty_message: str = "No records"


@dataclass(frozen=True)
class Tile:
    label: str
    value: str
    icon: str = "la-cube"
    tone: str = "neutral"  # neutral, success, danger, warning


@dataclass(frozen=True)
class ProgressCard:
    """One subject's progress: figures and the ratings over time (tenths, oldest first) as a small line."""

    title: str
    attempts: int
    latest: str
    best: str
    trend: list[int]
    href: str

    @property
    def points(self) -> str:
        """The trend as SVG polyline points in a 120 by 32 box; empty when a line cannot be drawn."""
        if len(self.trend) < 2:
            return ""
        step = 120 / (len(self.trend) - 1)
        return " ".join(f"{i * step:.1f},{30 - min(max(value, 0), 100) * 28 / 100:.1f}"
                        for i, value in enumerate(self.trend))


@dataclass(frozen=True)
class Brand:
    name: str
    subtitle: str = ""
    icon: str = "la-database"


@dataclass(frozen=True)
class NavItem:
    label: str
    href: str
    icon: str
    active: bool = False
    group: str = ""  # heading shown above the first link of a group
    menu_icon: str = ""  # when set, the group is a dropdown titled `group` with this icon; its items are consecutive


@dataclass(frozen=True)
class Page:
    current: int
    total: int
    base_url: str
    param: str = "page"  # the query parameter holding the page number


@dataclass(frozen=True)
class Field:
    name: str
    label: str
    type: str = "text"
    value: str = ""
    required: bool = False
    autocomplete: str = "off"
    placeholder: str = ""
    help: str = ""
    error: str = ""
    options: Sequence[tuple[str, str]] = ()
    checked: bool = False  # checkbox fields only
    accept: str = ""  # file fields only: the types the picker offers
    id: str = ""  # the element id when the name would repeat on a page; the name is posted either way


@dataclass(frozen=True)
class Badge:
    label: str
    tone: str = "neutral"  # neutral, success, danger, warning
    kind: str = "badge"
    href: str = ""  # makes the badge a link


@dataclass(frozen=True)
class Badges:
    """Several badges that wrap; the empty message shows when there are none."""

    items: Sequence[Badge]
    empty: str = ""
    kind: str = "badges"


@dataclass(frozen=True)
class Stacked:
    """A main value with a quieter line under it."""

    primary: str
    secondary: str = ""
    kind: str = "stacked"


@dataclass(frozen=True)
class Action:
    label: str
    icon: str
    get: str = ""  # opens the side panel
    post: str = ""  # runs and refreshes the page region named by target
    target: str = ""
    values: Mapping[str, str] = field(default_factory=dict)
    href: str = ""  # opens another page
    confirm: str = ""  # asked before posting
    new_tab: bool = False  # href opens in a new tab, safely
    disabled: bool = False  # shown but cannot be pressed


@dataclass(frozen=True)
class Actions:
    items: Sequence[Action]
    kind: str = "actions"


@dataclass(frozen=True)
class PickRow:
    """One thing that can be ticked."""

    value: str
    title: str
    detail: str = ""
    badges: Sequence[Badge] = ()
    actions: Actions | None = None
    checked: bool = False  # ticked when the page opens


@dataclass(frozen=True)
class PickList:
    """Rows to tick and post as `ids`. The second button posts `all=1`."""

    id: str
    action: str
    rows: Sequence[PickRow]
    button: str
    empty: str = ""
    all_button: str = ""
    target: str = ""  # page region the reply replaces; none when the reply redirects
    hidden: Sequence[tuple[str, str]] = ()  # names and values posted along with the ticks


@dataclass(frozen=True)
class QuestionCard:
    """A multiple-choice question being reviewed, with the text that supports its answer."""

    id: str
    text: str
    options: Sequence[str]
    correct: int  # position in options, from 0
    detail: str
    quote: str
    source: str
    passage: str
    badge: Badge
    actions: Actions


@dataclass(frozen=True)
class CopyText:
    """A value to pass on, with a button that copies it."""

    value: str
    label: str = "Copy"
    kind: str = "copy"


@dataclass(frozen=True)
class QuizQuestion:
    """A multiple-choice question being answered. It has nothing that says which option is right."""

    id: str
    number: int
    text: str
    marks: str
    options: Sequence[str]
    chosen: int | None  # position in options, from 0
    save_url: str  # each choice is posted here as `question` and `option`


@dataclass(frozen=True)
class Countdown:
    """The time left, which submits the form when it runs out."""

    seconds: int
    form_id: str
    sync_url: str = ""  # replies {"seconds": n}: the time left by the server's clock

    @property
    def shown(self) -> str:
        return f"{self.seconds // 60:02d}:{self.seconds % 60:02d}"


@dataclass(frozen=True)
class AnswerReview:
    """A question as it was answered, with the right option. For the person marking, not the one tested."""

    number: int
    text: str
    options: Sequence[str]
    chosen: int | None  # position in options, from 0
    correct: int
    marks: str


@dataclass(frozen=True)
class Step:
    key: str
    label: str
    state: str = "waiting"  # waiting, passed, failed


@dataclass(frozen=True)
class BatchProgress:
    """How far a batch of work has got, and what a person may do to it. Buttons post to `base`/<batch_id>/<action>."""

    label: str
    done: int
    failed: int
    total: int
    batch_id: str
    back: str  # the page to come back to after a button is pressed
    running: bool = False
    can_pause: bool = False
    can_resume: bool = False
    can_retry: bool = False
    base: str = "/batches"
    activity: Table | None = None  # what the CVs at work are doing, shown under the counts
    more: int = 0  # CVs of the batch not listed in `activity`

    @property
    def waiting(self) -> int:
        return max(self.total - self.done - self.failed, 0)


@dataclass(frozen=True)
class CompareCell:
    verdict: str  # met, partial, not_met or not_checked
    quote: str = ""


@dataclass(frozen=True)
class CompareColumn:
    name: str
    href: str
    facts: Sequence[str]  # short lines under the name


@dataclass(frozen=True)
class CompareLine:
    criterion: str
    kind: str  # must or nice
    cells: Sequence[CompareCell]  # one per column, in column order


@dataclass(frozen=True)
class CompareMatrix:
    """Several people side by side on the same criteria."""

    columns: Sequence[CompareColumn]
    lines: Sequence[CompareLine]
    only_this: Sequence[Sequence[str]]  # per column: the criteria only that person meets
    nobody: Sequence[str]  # criteria no one in the group meets
