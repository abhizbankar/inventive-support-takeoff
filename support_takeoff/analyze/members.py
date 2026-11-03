"""Finds slotted-channel members in a view.

A channel seen along its length is a closed 4-corner rectangle whose short side equals the
channel width (41.3 mm). Everything else (plates, brackets, L angles, channel profiles) is a part.
"""
import math
from dataclasses import dataclass

from .. import config
from ..reader.list_parser import Entity
from .views import View

Point = tuple[float, float]
SQUARE_TOL = 0.005  # sine of the angle (about 0.3 degrees) within which a member counts as horizontal / vertical


@dataclass
class Member:
    id: str
    entity: Entity
    p0: Point          # centreline start (drawing units)
    p1: Point          # centreline end
    width: float       # drawing units
    scale: float       # mm per unit
    step: float = 0.0  # coordinate uncertainty of the drawing (units); widens every tolerance
    size: float = config.CHANNEL_WIDTH_MM   # the configured member size (mm) its width matches

    @property
    def touch_tol(self) -> float:
        return config.TOUCH_TOL_MM / self.scale + self.step

    @property
    def axis(self) -> Point:
        length = math.dist(self.p0, self.p1)
        return ((self.p1[0] - self.p0[0]) / length, (self.p1[1] - self.p0[1]) / length)

    @property
    def length(self) -> float:
        return math.dist(self.p0, self.p1)

    @property
    def length_mm(self) -> float:
        return self.length * self.scale

    @property
    def direction(self) -> str:
        # drafting leaves members a few hundredths of a degree off square (0.4 mm over 378 mm in the external
        # batch); a member actually set at an angle is several degrees off
        ax, ay = self.axis
        if abs(ay) < SQUARE_TOL:
            return "x"
        if abs(ax) < SQUARE_TOL:
            return "y"
        return "skew"

    def local(self, p: Point) -> tuple[float, float]:
        """(u, v): distance of p along the centreline from p0, and across it."""
        ax, ay = self.axis
        dx, dy = p[0] - self.p0[0], p[1] - self.p0[1]
        return dx * ax + dy * ay, -dx * ay + dy * ax

    def faces_along_axis_of(self, other: "Member") -> tuple[float, float]:
        """This member's two side faces, as positions along `other`'s centreline."""
        u, _ = other.local(((self.p0[0] + self.p1[0]) / 2, (self.p0[1] + self.p1[1]) / 2))
        return u - self.width / 2, u + self.width / 2


@dataclass
class Part:
    entity: Entity
    bbox: tuple[float, float, float, float]
    kind: str  # "plate", "profile", "part"


def _corners(e: Entity) -> list[Point] | None:
    pts = e.points[:-1] if len(e.points) == 5 and e.points[0] == e.points[-1] else e.points
    if len(pts) != 4 or any(e.bulges) or not e.closed and pts[0] != pts[-1]:
        return None
    for i in range(4):  # all corners must be right angles
        a, b, c = pts[i - 1], pts[i], pts[(i + 1) % 4]
        v1, v2 = (a[0] - b[0], a[1] - b[1]), (c[0] - b[0], c[1] - b[1])
        n1, n2 = math.hypot(*v1), math.hypot(*v2)
        if n1 == 0 or n2 == 0 or abs(v1[0] * v2[0] + v1[1] * v2[1]) / (n1 * n2) > 0.01:
            return None
    return pts


def find_members(view: View, scale: float, precision: int = 4) -> tuple[list[Member], list[Part]]:
    step = 10.0 ** -precision          # a width (two coordinates) is uncertain by one printed step
    width_tol = config.WIDTH_TOL_MM / scale + step
    channel_ws = {w / scale: w for w in config.CHANNEL_WIDTHS_MM}
    members, parts, seen = [], [], set()
    for e in view.of_kind("LWPOLYLINE", "POLYLINE"):
        corners = _corners(e)
        key = tuple(sorted((round(x, 3), round(y, 3)) for x, y in (corners or e.points)))
        if key in seen:  # the extractor sometimes draws the same outline twice
            continue
        seen.add(key)
        if corners is None:
            kind = "profile" if len(e.points) >= 12 else "part"
            parts.append(Part(e, e.bbox, kind))
            continue
        edges = [(corners[i], corners[(i + 1) % 4]) for i in range(4)]
        short = min(edges, key=lambda ed: math.dist(*ed))
        long_len = max(math.dist(*ed) for ed in edges)
        short_len = math.dist(*short)
        size = next((mm for w, mm in channel_ws.items() if abs(short_len - w) <= width_tol), None)
        if size and long_len > 1.2 * short_len:
            i = edges.index(short)
            opposite = edges[(i + 2) % 4]
            p0 = ((short[0][0] + short[1][0]) / 2, (short[0][1] + short[1][1]) / 2)
            p1 = ((opposite[0][0] + opposite[1][0]) / 2, (opposite[0][1] + opposite[1][1]) / 2)
            if (p1[0], p1[1]) < (p0[0], p0[1]):  # consistent direction: towards +x / +y
                p0, p1 = p1, p0
            members.append(Member("", e, p0, p1, short_len, scale, step, size))
        else:
            # end/base plates are drawn edge-on: 6-12 mm thick and far longer than thick
            plate = short_len * scale < 15 and long_len >= 3 * short_len and long_len * scale >= config.CHANNEL_WIDTH_MM
            parts.append(Part(e, e.bbox, "plate" if plate else "part"))
    members.sort(key=lambda m: -m.length)
    for i, m in enumerate(members, 1):
        m.id = f"m{i}"
    return members, parts
