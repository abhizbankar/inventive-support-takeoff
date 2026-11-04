# 3. Flag only differences, and never guess

## Context

The tool replaces hand measuring for a client report, so a wrong number costs far more than a tag to check. Early versions also flagged anything slightly unusual, such as inferred edges or x.5 rounding, which buried the real problems.

## Decision

If a drawing matches its type on the sheet, measure and report it. Hold a tag back only when it differs from the sheet, and say why in plain words. When a value can't be proved, such as a missing edge, two types that look the same, or another scale, hold it back rather than give a likely value. Coordinates are kept as decimals to 0.001 mm and rounded half-up once, at the end.

## Consequences

Some tags need a person, and the review has to make that quick. Matches that needed views renamed or turned must also be proved by the drawing's own dimensions. Look-alike types are named as such, and the tool goes by the client list.
