# 1. The sheet gives instructions, the drawing gives values

## Context

The client's type sheet PDF shows how to measure each type, with no real lengths. The client can revise it at any time. Drawings carry their own A, B and C dimensions, but those are generic extents, not the sheet's letters.

## Decision

Everything about a type is read from the loaded PDF: its views, parts, and the edges each letter runs between. Every length is computed from the DWG's geometry. No per-type rules exist in code.

## Consequences

A revised sheet needs no code change: when the client revised one, re-running the batch was enough. A sheet drafted very differently shows "Can't read …" and its tags go to manual work. A "special case for Type N" would break this, so reader fixes must be general.
