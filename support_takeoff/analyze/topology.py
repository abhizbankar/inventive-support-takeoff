"""Joints between channel members in one view.

T  - the end of one member (branch) butts against the side of another (main), away from main's ends.
L  - the same, but at (within a channel width of) one of main's ends: a corner.
X  - two members cross over each other.
"""
from collections import Counter
from dataclasses import dataclass

from .members import Member, Part


@dataclass
class Joint:
    kind: str          # "T", "L" or "X"
    main: Member       # member whose side is touched
    branch: Member     # member whose end touches it
    u: float           # position along main's centreline (drawing units)


def _ends(m: Member):
    return (m.p0, m.p1)


def find_joints(members: list[Member]) -> list[Joint]:
    joints = []
    for main in members:
        for branch in members:
            if branch is main:
                continue
            ax, ay = main.axis
            bx, by = branch.axis
            if abs(ax * bx + ay * by) > 0.05:  # only perpendicular members form joints
                continue
            tol = main.touch_tol
            touching = []
            for end in _ends(branch):
                u, v = main.local(end)
                if -tol <= u <= main.length + tol and abs(v) <= main.width / 2 + tol:
                    touching.append(u)
            if len(touching) == 1:
                u = touching[0]
                at_end = u <= main.width + tol or u >= main.length - main.width - tol
                joints.append(Joint("L" if at_end else "T", main, branch, u))
            elif not touching and id(main) < id(branch):
                # crossing: each centreline passes through the other's span
                u, v0 = main.local(branch.p0)
                _, v1 = main.local(branch.p1)
                bu, _ = branch.local(main.p0)
                if 0 < u < main.length and v0 * v1 < 0 and 0 < -bu < branch.length + main.length:
                    joints.append(Joint("X", main, branch, u))
    # An L corner is found from both members' side; keep one.
    unique, seen = [], set()
    for j in joints:
        key = (j.kind, frozenset((id(j.main), id(j.branch)))) if j.kind == "L" else (j.kind, id(j.main), id(j.branch))
        if key not in seen:
            seen.add(key)
            unique.append(j)
    return unique


def signature(members: list[Member], joints: list[Joint]) -> dict[str, int]:
    counts = Counter(j.kind for j in joints)
    return {"channels": len(members), "T": counts["T"], "L": counts["L"], "X": counts["X"]}


def anchored_end(member: Member, parts: list[Part]) -> str | None:
    """Which end ("p0"/"p1") of a member sits against a base plate, if any."""
    tol = member.touch_tol
    for part in parts:
        if part.kind != "plate":
            continue
        x0, y0, x1, y1 = part.bbox
        for name, (px, py) in (("p0", member.p0), ("p1", member.p1)):
            if x0 - tol <= px <= x1 + tol and y0 - tol <= py <= y1 + tol:
                return name
    return None
