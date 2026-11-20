# STATE.md — Project Memory

> **Last Updated**: 2026-11-20 08:21
> **Milestone**: `v6.0` (planned)

## Current Position
- **Milestone**: `v6.0` — Multi-Lane & Multi-Instance Order Timeline (`warehouse_sim`)
- **Phase**: Not started (`1` phase planned)
- **Task**: Milestone created
- **Status**: Milestone planned

## Last Session Summary
- Created Milestone `v6.0` (1 phase) to upgrade `/orders` (`OrderTimelineChart.tsx` + `get_order_timeline`) with separate vertical sub-lanes per stage type (`PLANNED`, `REPACKING`, `PICKING`, `SHIPPING`/`SHIPPED`, `BLOCKED`) and separate emission/display for multiple instances of the same stage on a single PIO.
- Previous milestone `v5.0` completed and archived in `.gsd/milestones/v5.0/` (`344/344` pytest, `247/247` Vitest).

## In-Progress Work
- None.

## Blockers
- None.

## Next Steps
1. Run `/plan 1` to create Phase 1 execution plans.
