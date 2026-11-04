# 4. The sheet's red arrows decide the letters

## Context

The tool and the engineers' hand reports sometimes disagree. On the samples the drawing was usually right: hand reports mix rounding with cutting off, and carry typing slips.

## Decision

The red arrow tips decide where each letter starts and ends. The hand report never overrides them. Rulings from the user:

- Measure A exactly as marked: from its free end to the other member's face, even when A runs past the corner.
- Measure B in full, from the support's outer edge to B's end, including any stub past A's outer face.
- A letter drawn to a base plate's outer face runs to that face.
- On an L of two channels, the member carrying the end plate or bracket is B on the types that show it there. Brackets always matter: if one sits on another side, check whether another type matches.

## Consequences

Some tags differ from hand reports on purpose. Differences from `tools/evaluate_batch.py` are things to check, not failures.
