"""Typed data that pages inject into components."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import ClassVar


@dataclass(frozen=True)
class Column:
    key: str
    label: str
    select_all: bool = False  # the header is a box that ticks every Check in the column


@dataclass(frozen=True)
class Check:
    """A box in a table row. Its table's id is what buttons marked data-needs-selection name."""

    name: str
    value: str
    label: str  # read aloud; nothing is shown beside the box
    disabled: bool = False
    kind: str = "check"


@dataclass(frozen=True)
class Status:
    """Where something stands, as a coloured icon."""

    state: str  # waiting, running, stuck, done or failed
    label: str  # read aloud and shown on hover
    kind: str = "status"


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
class ViewTab:
    """One view of a page: its name and, under it, what it holds."""

    label: str
    hint: str
    icon: str
    href: str
    active: bool = False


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
    rows: int = 4  # textarea fields only: how tall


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
    panel: bool = False  # `post` answers with something for the side panel instead of refreshing the page


@dataclass(frozen=True)
class Actions:
    items: Sequence[Action]
    kind: str = "actions"


@dataclass(frozen=True)
class Choice:
    """A drop-down in a table cell that posts as soon as it is changed."""

    name: str
    post: str
    options: Sequence[tuple[str, str]]
    selected: str = ""
    label: str = ""  # read aloud: which row the drop-down is for
    note: str = ""  # a warning under it
    kind: str = "choice"


@dataclass(frozen=True)
class GraphNode:
    """One box of a pipeline picture. `state` is pending, running, done, failed or skipped."""

    key: str
    label: str
    x: int
    y: int
    state: str = "pending"
    caption: str = ""


@dataclass(frozen=True)
class GraphEdge:
    src: str
    dst: str


@dataclass(frozen=True)
class PipelineGraph:
    """The boxes and arrows of a pipeline, and where its live events come from (a server-sent events address)."""

    id: str
    nodes: Sequence[GraphNode]
    edges: Sequence[GraphEdge]
    stream_url: str
    width: int = 710
    height: int = 356
    node_width: int = 150
    node_height: int = 76

    def paths(self) -> list[tuple[str, str]]:
        """Each arrow as (key, SVG path): straight along a row, otherwise an elbow between the two boxes."""
        by_key = {node.key: node for node in self.nodes}
        out = []
        for edge in self.edges:
            a, b = by_key[edge.src], by_key[edge.dst]
            w, h = self.node_width, self.node_height
            if a.y == b.y:
                path = f"M{a.x + w},{a.y + h // 2} H{b.x}"
            elif b.x > a.x:  # to a box further right and on another row
                mid = a.x + w + (b.x - a.x - w) // 2
                path = f"M{a.x + w},{a.y + h // 2} H{mid} V{b.y + h // 2} H{b.x}"
            else:  # back to the left, down to the next row
                mid = (a.y + h + b.y) // 2
                path = f"M{a.x + w // 2},{a.y + h} V{mid} H{b.x + w // 2} V{b.y}"
            out.append((f"{edge.src}-{edge.dst}", path))
        return out


@dataclass(frozen=True)
class EmailSegment:
    """A stretch of an email's text. `kinds` is what it supports: "sentiment", "category", both, or neither."""

    text: str
    kinds: tuple[str, ...] = ()


@dataclass(frozen=True)
class HighlightedEmail:
    """An email's whole text cut into segments, and the (kind, quote) pairs that could not be found in it."""

    segments: Sequence[EmailSegment]
    missing: Sequence[tuple[str, str]] = ()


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


@dataclass(frozen=True)
class ChartPoint:
    label: str
    value: float
    shown: str  # the value as a person reads it


@dataclass(frozen=True)
class ChartBar:
    label: str
    shown: str
    path: str  # empty when the value is zero
    middle: float
    hit_x: float
    hit_width: float
    tick: bool  # whether the label is written under this column


@dataclass(frozen=True)
class ChartLine:
    y: float
    label: str


@dataclass(frozen=True)
class ChartArea:
    line: str
    shape: str
    last_x: float
    last_y: float


@dataclass(frozen=True)
class ColumnChart:
    """One series of columns, or a filled line with style "area". `top` is the value the highest gridline stands for,
    with its label and the middle's."""

    title: str
    points: Sequence[ChartPoint]
    top: float
    top_label: str
    middle_label: str
    zero_label: str = "0"
    empty: str = "Nothing in this period."
    width: int = 960
    height: int = 220
    left: int = 72  # room for the value labels
    headroom: int = 18  # room for the top label, set large in a narrow column
    footer: int = 24  # room for the labels under the columns
    max_ticks: int = 10
    style: str = "columns"  # columns | area
    kind: ClassVar[str] = "columns"

    def area(self) -> ChartArea:
        """The line through each column's middle, and the same shape closed on the baseline."""
        slot = (self.width - self.left) / max(len(self.points), 1)
        full = self.baseline - self.headroom
        at = [(round(self.left + (i + 0.5) * slot, 1), round(self.baseline - full * p.value / self.top, 1))
              for i, p in enumerate(self.points)]
        line = "M" + " L".join(f"{x},{y:g}" for x, y in at)
        return ChartArea(line, f"{line} L{at[-1][0]},{self.baseline} L{at[0][0]},{self.baseline} Z", *at[-1])

    @property
    def baseline(self) -> int:
        return self.height - self.footer

    @property
    def has_values(self) -> bool:
        return self.top > 0 and any(point.value > 0 for point in self.points)

    def gridlines(self) -> list[ChartLine]:
        full = self.baseline - self.headroom
        return [ChartLine(self.headroom, self.top_label), ChartLine(self.headroom + full / 2, self.middle_label),
                ChartLine(self.baseline, self.zero_label)]

    def bars(self) -> list[ChartBar]:
        """Columns at most 24 wide with a rounded top, standing on the baseline."""
        slot = (self.width - self.left) / max(len(self.points), 1)
        wide = max(min(slot - 2, 24), 1)
        every = -(-len(self.points) // self.max_ticks) or 1
        out = []
        for index, point in enumerate(self.points):
            x = self.left + index * slot + (slot - wide) / 2
            tall = max((self.baseline - self.headroom) * point.value / self.top, 1) if point.value > 0 else 0
            path = ""
            if tall:
                r, y = min(4, wide / 2, tall), self.baseline - tall
                path = (f"M{x:.1f},{self.baseline} V{y + r:.1f} Q{x:.1f},{y:.1f} {x + r:.1f},{y:.1f} "
                        f"H{x + wide - r:.1f} Q{x + wide:.1f},{y:.1f} {x + wide:.1f},{y + r:.1f} V{self.baseline} Z")
            out.append(ChartBar(point.label, point.shown, path, round(x + wide / 2, 1),
                                round(self.left + index * slot, 1), round(slot, 1), index % every == 0))
        return out
