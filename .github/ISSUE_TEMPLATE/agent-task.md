---
name: Agent task
about: A small, well-specified task for the coding agent (OpenCode via the Hermes orchestrator)
title: ""
labels: []
---

<!-- Keep it small: one slice, about 300 changed lines or less, 4 files or fewer.
     Bigger work: split it into several issues.
     The orchestrator skips issues whose Goal, Acceptance criteria or Test commands
     are empty or placeholder-only. Add the `agent-ready` label by hand only after
     every section below is filled in. -->

## Goal
<!-- One or two sentences: what should be true after this change, and why. -->

## Acceptance criteria
- [ ] <!-- observable, testable outcome -->
- [ ] <!-- ... -->

## Files in scope
<!-- Paths the agent may change. Anything else is out of scope. -->

## Test commands
<!-- Exact commands that must pass, e.g. `cd backend && uv run pytest tests/test_x.py` -->

## Out of scope

## Decisions already made
<!-- Data sources, libraries, naming, API shape: anything the agent must not guess.
     If a product decision is still open, add the `needs-decision` label instead of `agent-ready`. -->
