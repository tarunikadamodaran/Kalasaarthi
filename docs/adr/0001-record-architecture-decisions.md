# ADR-0001: Record Architecture Decisions

- **Status:** Accepted
- **Date:** 2026-12-11

## Context
KalaSaarthi is being built/upgraded from an incomplete repository state into a production-grade marketplace with strict engineering, security, and operational constraints. Significant technical choices need durable documentation alongside the codebase.

## Decision
We will record every significant architectural decision as a numbered Markdown file in `docs/adr/NNNN-short-title.md` following the Context / Decision / Consequences format.

## Consequences
- Future contributors can trace why specific libraries, data structures, and operational trade-offs were chosen.
- Whenever implementation discoveries require deviating from the initial target architecture, a superseding or amending ADR will be added.
