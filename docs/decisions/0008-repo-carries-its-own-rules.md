# 8. The repo carries its own rules

## Context

The standard's rules, git identity, signing and hooks are installed in Ubuntu. A clone on Windows gets none of them, and Windows tools have their own settings.

## Decision

The repo holds what it needs: the rules in `CLAUDE.md`, attribution off in `.claude/settings.json`, and the standard's hooks in `.claude/git-hooks/`, turned on per clone with the commands in `docs/DEVELOPMENT.md`.

The standard's `docs/LESSONS.md` replaces the earlier `docs/learnings.md`: lessons became dated lines and the reasoning became these decisions.

Commits made on Windows aren't signed, because signing keys belong to the Ubuntu setup and adding one to a work laptop is the user's call.

## Consequences

Any clone behaves the same once its setup steps are done. Hooks need turning on in each clone. Commits show as unverified on GitHub until a signing key exists on Windows. The hooks are copies: if the standard's hooks change, update these too.
