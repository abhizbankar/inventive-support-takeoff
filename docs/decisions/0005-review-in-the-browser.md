# 5. Review in the browser, and teach once

## Context

Held-back tags need a person, and most of them are right. Measuring in CAD is the slow part being replaced. The user chose coded rules over per-drawing calls to an outside service.

## Decision

The review is in the browser. Enter confirms the tool's values and opens the next tag. Marking a side is two clicks and a letter. The first tag of a type marked by hand becomes that type's rule, saved in `taught\`, and the type's other held-back tags are measured again with it. A wrong lesson can be forgotten.

*Confirm all* unlocks only after five tags in a row are confirmed without a correction, and needs a second click. It skips tags that don't fully fit, says why, and marks the ones it confirmed, in their own tab and in the report. The sheet's picture can be turned and mirrored to lie as the drawing does, with the writing kept upright.

## Consequences

A review can take seconds a tag. Every confirmation is listed in the report's FIXED IN REVIEW column. Taught rules are client data and stay on the PC, so a new PC starts without them.
