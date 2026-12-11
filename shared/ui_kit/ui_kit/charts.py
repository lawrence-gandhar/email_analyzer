"""Charts as geometry: each works out where its marks go, and its template only writes them as SVG. No inline
style or script is needed, which the content security policy would drop."""

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import ClassVar


@dataclass(frozen=True)
class Slice:
    label: str
    value: int
    tone: str  # success | warning | danger | neutral | series-1 .. series-4


@dataclass(frozen=True)
class Arc:
    slice: Slice
    length: float
    rest: float
    offset: float


@dataclass(frozen=True)
class DonutChart:
    kind: ClassVar[str] = "donut"
    title: str
    slices: Sequence[Slice]
    caption: str
    empty: str = "Nothing in this period."
    radius: int = 62

    @property
    def total(self) -> int:
        return sum(s.value for s in self.slices)

    @property
    def has_values(self) -> bool:
        return self.total > 0

    def arcs(self) -> list[Arc]:
        shown = [s for s in self.slices if s.value > 0]
        around, at, out = 2 * math.pi * self.radius, 0.0, []
        gap = 3 if len(shown) > 1 else 0
        for item in shown:
            share = around * item.value / self.total
            out.append(Arc(item, round(share - gap, 2), round(around - share + gap, 2), round(-at, 2)))
            at += share
        return out


@dataclass(frozen=True)
class Flow:
    path: tuple[str, ...]  # one name for each column
    value: int
    tone: str


@dataclass(frozen=True)
class FlowNode:
    name: str
    value: int
    column: int
    x: float
    y: float
    height: float


@dataclass(frozen=True)
class Ribbon:
    path: str
    tone: str
    title: str


@dataclass(frozen=True)
class FlowChart:
    """Bands from each column to the next, as thick as what takes that way."""

    kind: ClassVar[str] = "flow"
    title: str
    headings: Sequence[str]
    orders: Sequence[Sequence[str]]  # per column: the names from the top down
    flows: Sequence[Flow]
    empty: str = "Nothing to follow yet."
    width: int = 960
    height: int = 300
    node_width: int = 12
    margin: int = 150
    gap: int = 14
    top: int = 28

    @property
    def has_values(self) -> bool:
        return any(f.value > 0 for f in self.flows)

    def column_x(self, column: int) -> float:
        return self.margin + column * (self.width - 2 * self.margin - self.node_width) / (len(self.headings) - 1)

    def _totals(self, column: int) -> list[tuple[str, int]]:
        found = [(name, sum(f.value for f in self.flows if f.path[column] == name)) for name in self.orders[column]]
        return [(name, value) for name, value in found if value > 0]

    def _scale(self) -> float:
        columns = [self._totals(i) for i in range(len(self.headings))]
        tallest = max(sum(value for _, value in column) for column in columns)
        most = max(len(column) for column in columns)
        return (self.height - self.top - self.gap * (most - 1)) / tallest

    def nodes(self) -> list[FlowNode]:
        if not self.has_values:
            return []
        scale, out = self._scale(), []
        for column in range(len(self.headings)):
            y = float(self.top)
            for name, value in self._totals(column):
                out.append(FlowNode(name, value, column, round(self.column_x(column), 1), round(y, 1),
                                    round(value * scale, 1)))
                y += value * scale + self.gap
        return out

    def ribbons(self) -> list[Ribbon]:
        if not self.has_values:
            return []
        scale, nodes, out = self._scale(), {(n.column, n.name): n for n in self.nodes()}, []
        for column in range(len(self.headings) - 1):
            joined: dict[tuple[str, str, str], int] = {}
            for flow in self.flows:
                key = (flow.path[column], flow.path[column + 1], flow.tone)
                joined[key] = joined.get(key, 0) + flow.value
            order = sorted(joined, key=lambda k: (self.orders[column].index(k[0]),
                                                  self.orders[column + 1].index(k[1]), k[2]))
            used: dict[tuple[int, str], float] = {}
            for source, target, tone in order:
                value = joined[source, target, tone]
                if value <= 0:
                    continue
                a, b, thick = nodes[column, source], nodes[column + 1, target], value * scale
                y0 = a.y + used.get((column, source), 0)
                y1 = b.y + used.get((column + 1, target), 0)
                used[column, source] = used.get((column, source), 0) + thick
                used[column + 1, target] = used.get((column + 1, target), 0) + thick
                x0, x1 = a.x + self.node_width, b.x
                middle = (x0 + x1) / 2
                path = (f"M{x0:.1f},{y0:.1f} C{middle:.1f},{y0:.1f} {middle:.1f},{y1:.1f} {x1:.1f},{y1:.1f} "
                        f"L{x1:.1f},{y1 + thick:.1f} C{middle:.1f},{y1 + thick:.1f} {middle:.1f},{y0 + thick:.1f} "
                        f"{x0:.1f},{y0 + thick:.1f} Z")
                out.append(Ribbon(path, tone, f"{source} to {target}: {value}"))
        return out


def initials(name: str) -> str:
    words = [w for w in name.replace(".", " ").replace("<", " ").replace(">", " ").split() if w[0].isalnum()]
    if len(words) > 1 and "." not in name:
        return (words[0][0] + words[1][0]).upper()
    return (words[0][:2] if words else "?").upper()


@dataclass(frozen=True)
class Dot:
    label: str
    score: int  # health out of 100
    tone: str
    weight: int  # how much is open with them


@dataclass(frozen=True)
class PlacedDot:
    dot: Dot
    x: float
    y: float
    radius: int
    initials: str


@dataclass(frozen=True)
class HealthMap:
    """A round map: the healthier a client, the nearer the middle."""

    kind: ClassVar[str] = "health"
    title: str
    dots: Sequence[Dot]
    empty: str = "No client has a health score yet."
    note: str = ""
    size: int = 440

    @property
    def has_values(self) -> bool:
        return bool(self.dots)

    @property
    def rings(self) -> list[float]:
        full = self.size / 2 - 24
        return [round(full * part, 1) for part in (0.34, 0.67, 1.0)]

    def placed(self) -> list[PlacedDot]:
        middle, full, out = self.size / 2, self.size / 2 - 24, []
        for index, dot in enumerate(self.dots):
            away = 34 + (100 - dot.score) / 100 * (full - 34)
            angle = 2 * math.pi * index / len(self.dots) - math.pi / 2
            out.append(PlacedDot(dot, round(middle + away * math.cos(angle), 1),
                                 round(middle + away * math.sin(angle), 1), 13 + min(dot.weight, 6) * 2,
                                 initials(dot.label)))
        return out


@dataclass(frozen=True)
class Bubble:
    lane: str
    days: int  # since the last sign
    label: str
    tone: str


@dataclass(frozen=True)
class PlacedBubble:
    bubble: Bubble
    x: float
    y: float
    initials: str


@dataclass(frozen=True)
class MomentumChart:
    """One lane for each stage; the further right a bubble, the longer since anything was heard."""

    kind: ClassVar[str] = "momentum"
    title: str
    lanes: Sequence[str]
    bubbles: Sequence[Bubble]
    quiet_after: int
    empty: str = "No opportunity is open."
    width: int = 960
    lane_height: int = 68
    left: int = 130

    @property
    def has_values(self) -> bool:
        return bool(self.bubbles)

    @property
    def height(self) -> int:
        return self.lane_height * len(self.lanes) + 28

    @property
    def span(self) -> int:
        return max([self.quiet_after * 2, 1, *(b.days for b in self.bubbles)])

    def x_of(self, days: float) -> float:
        return round(self.left + 24 + days / self.span * (self.width - self.left - 48), 1)

    @property
    def quiet_x(self) -> float:
        return self.x_of(self.quiet_after)

    def placed(self) -> list[PlacedBubble]:
        seen: dict[str, int] = {}
        out = []
        for bubble in self.bubbles:
            lane = list(self.lanes).index(bubble.lane)
            nth = seen[bubble.lane] = seen.get(bubble.lane, -1) + 1
            shift = (0, -15, 15)[nth % 3]  # so neighbours in one lane do not sit on each other
            out.append(PlacedBubble(bubble, self.x_of(bubble.days), lane * self.lane_height + self.lane_height / 2
                                    + shift, initials(bubble.label)))
        return out


@dataclass(frozen=True)
class Mark:
    row: str
    offset: int  # days from today; negative is past
    state: str  # done | due | unconfirmed | overdue
    text: str


@dataclass(frozen=True)
class PlacedMark:
    mark: Mark
    x: float
    y: float


@dataclass(frozen=True)
class Runway:
    """A line for each client with what was promised on it, by its date."""

    kind: ClassVar[str] = "runway"
    title: str
    marks: Sequence[Mark]
    ticks: Sequence[tuple[int, str]]
    empty: str = "Nothing has a date."
    note: str = ""
    back: int = 14
    ahead: int = 42
    width: int = 960
    row_height: int = 34
    left: int = 180
    header: int = 22

    def _shown(self) -> list[Mark]:
        # What is late stays, however old; the rest must fall inside the window.
        return [m for m in self.marks if m.offset <= self.ahead and (m.offset >= -self.back or m.state == "overdue")]

    @property
    def has_values(self) -> bool:
        return bool(self._shown())

    @property
    def rows(self) -> list[str]:
        return list(dict.fromkeys(m.row for m in self._shown()))

    @property
    def height(self) -> int:
        return self.header + self.row_height * len(self.rows) + 4

    def x_of(self, offset: int) -> float:
        offset = max(offset, -self.back)
        return round(self.left + 10 + (offset + self.back) / (self.back + self.ahead) * (self.width - self.left - 44), 1)

    def placed(self) -> list[PlacedMark]:
        rows = self.rows
        return [PlacedMark(m, self.x_of(m.offset), self.header + rows.index(m.row) * self.row_height
                           + self.row_height / 2) for m in self._shown()]
