# Phase 5 Research: Disable Auto-Checkpoints, Simplify UI, and Fix WarehouseMap Layout & Scrolling

**Phase:** 5  
**Level:** 2  
**Date:** 2026-11-14  

---

## 1. Constant Checkpoint Creation & Scheduling (`warehouse_sim/src/` & `warehouse_sim/backend/`)

### Where Checkpoints Are Constantly Created or Scheduled
- **Configuration (`warehouse_sim/src/config_schema.py:20-29`):**  
  `ClockConfig` defines `checkpoint_interval_sim_s` (default `300.0`, `gt=0.0`) and `max_retained_auto_checkpoints` (default `64`, `ge=1`).
- **Initial Scheduling at Bootstrap (`warehouse_sim/src/simulation/bootstrap.py:398-407`):**  
  `StateBootstrapper.initialize_state_from_config` schedules the first `EventType.AUTO_SAVE_CHECKPOINT` event at `sim_time = round(config.clock.checkpoint_interval_sim_s, 6)` with `priority=90`.
  *(Note: `bootstrap.py:427-429` also creates the one-time `t=0.0` `GENESIS` checkpoint via `uow.states.create_checkpoint(state.id, "GENESIS", CheckpointType.GENESIS)`.)*
- **Recurring Scheduling & Creation (`warehouse_sim/src/simulation/engine.py:231-253`, `873`):**  
  When `EventType.AUTO_SAVE_CHECKPOINT` is popped (`engine.py:873`), `_handle_auto_save_checkpoint` (`engine.py:231-253`):
  1. Schedules the next `AUTO_SAVE_CHECKPOINT` at `event.sim_time + self.config.clock.checkpoint_interval_sim_s` (`engine.py:238-247`).
  2. Calls `self.create_checkpoint(checkpoint_name=f"AUTO-{int(event.sim_time)}", checkpoint_type=CheckpointType.AUTO, uow=uow)` (`engine.py:249-253`), which clones the entire active `SimulationState` (`database.py:532-570`) and prunes old `AUTO` checkpoints (`engine.py:965-974`, `1010-1011`).
- **Backend (`warehouse_sim/backend/runtime.py:222-223`, `887-906`):**  
  The backend does **not** schedule periodic checkpoints on its own; `runtime.py:222-223` only triggers `self.manager.save_state(checkpoint_name)` on an explicit `"save_state"` control action (which calls `SimulationService.save_state` -> `self._engine.create_checkpoint(ckpt_name, CheckpointType.MANUAL)` at `sim_service.py:499`).

### How to Disable/Skip Constant Checkpoint Creation Without Deleting Background Logic
- Add a config flag (e.g., `enable_auto_checkpoints: bool = Field(default=False, ...)` on `ClockConfig` in `config_schema.py:16-30`), or guard both scheduling sites:
  1. In `bootstrap.py:398-407`: only schedule the initial `EventType.AUTO_SAVE_CHECKPOINT` if `config.clock.enable_auto_checkpoints` is `True`.
  2. In `engine.py:231-253` (`_handle_auto_save_checkpoint`): early-return if `not self.config.clock.enable_auto_checkpoints` (so even loaded states that already had a queued `AUTO_SAVE_CHECKPOINT` event will not create `AUTO` checkpoints or reschedule new ones).
- **Preserved Background Logic:** Keep `database.py:532-650` (`create_checkpoint`, `restore_checkpoint_into_active`), `engine.py:965-1074` (`_prune_auto_checkpoints`, `create_checkpoint`, `revert_to_checkpoint`, `restart_from_genesis`, `rewind_to_time`), `bootstrap.py:427` (`GENESIS` checkpoint), and `sim_service.py:499` (`MANUAL` checkpoint) completely intact.
- **Test Impact:** `warehouse_sim/tests/test_simulation_bootstrap.py:131` asserts `"AUTO_SAVE_CHECKPOINT" in event_types`; if `enable_auto_checkpoints` defaults to `False`, that test should either pass `enable_auto_checkpoints=True` or be updated accordingly.

---

## 2. Live Stream & Checkpoint UI, State, and WebSocket Logic

### Where It Is Implemented
- **Frontend UI (`ControlHeader.tsx`):**
  - `ControlHeader.tsx:159-197`: **"Save State" / Checkpoint UI** (`showSaveInput`, `checkpointName`, form calling `saveState(name)`).
  - `ControlHeader.tsx:80-83`, `202-232`: **Mode Toggle Switch** (`handleModeToggle` toggling between `'LIVE STREAM'`/`'WS LIVE'` and `'REPLAY SCRUBBER'`/`'HISTORICAL'` via `setMode`).
- **Frontend UI (`App.tsx` & `ReplayTimeline.tsx`):**
  - `App.tsx:6`, `119-127`: Renders `<ReplayTimeline />` inside `<footer id="replay-timeline-slot" data-testid="replay-timeline-slot">`.
  - `ReplayTimeline.tsx:216-252`, `255-405`: Renders `LIVE STREAM` indicator (`mode-live-indicator`), `HISTORICAL REPLAY` indicator (`mode-replay-indicator`), `Return to LIVE` button (`return-to-live-btn`), replay play/pause/speed controls, timeline scrubber, rewind confirmation, and `Checkpoint` markers.
- **Frontend State & Services (`useSimStore.ts`, `api.ts`, `websocket.ts`):**
  - `useSimStore.ts:80`, `308-384`: `mode` (defaults to `'LIVE'`), `saveState`, `setMode`, `setReplaySpeed`, `setReplayPlaying`, `rewindToTime`, `scrubToTime`, `fetchTimeline`.
- **Backend (`runtime.py`, `websocket.py`, `routes.py`, `schemas.py`):**
  - `runtime.py:76`, `123-189`: `ClientSession.mode` (`"LIVE" | "REPLAY"`), 30 Hz broadcast loop to `"LIVE"` WebSocket clients.
  - `websocket.py:40-103`: Handles `"live"` and `"scrub"` WebSocket actions.
  - `routes.py:192-206`: Historical snapshot reconstruction via `sim_time` query param.

### What to Remove/Adjust in the Website Interface vs. Keep in Background Code
- **Remove from Website Interface:**
  1. In `ControlHeader.tsx`: Remove the `Save State` button and checkpoint name input form (`lines 48-49, 68-78, 159-197`) and the `LIVE STREAM` / `REPLAY SCRUBBER` mode toggle button (`lines 80-83, 202-232`), along with unused imports (`BookmarkPlus`, `Film`, `Check`, `SimMode`, `saveState`, `setMode`, `isSavingState`).
  2. In `App.tsx`: Remove the `<ReplayTimeline />` import (`line 6`) and the `<footer id="replay-timeline-slot">...</footer>` block (`lines 119-127`).
- **Keep Intact in Background Code:**
  - Keep `useSimStore.ts` (`mode: 'LIVE'`, WebSocket streaming, `saveState`, `setMode`, `scrubToTime`, `rewindToTime`, `fetchTimeline`), `services/api.ts`, `services/websocket.ts`, `ReplayTimeline.tsx` (module), and all backend checkpoint/replay/WebSocket logic (`runtime.py`, `websocket.py`, `routes.py`, `schemas.py`).
- **Test Impact:** `warehouse_sim/frontend/src/__tests__/App.test.tsx:146,203-208` asserts `replay-timeline-slot` and `replay-timeline` are rendered; `ControlHeader.test.tsx` should also be checked for assertions on `Save State` or `LIVE STREAM`.

---

## 3. `WarehouseMap.tsx` & `ZoneCard.tsx` Dimensions, Layouts, and Required Widths

### Current `foreignObject` & Zone Container Dimensions (`WarehouseMap.tsx:18-32`, `445-533`)
Current SVG coordinate space is `1400 x 700` (`y=40`, `height=620` for all 5 zones):

| Zone | Current `x` | Current `width` | Inner Content Width (`p-3` = -24px) | Current Layout & Clipping/Overflow Issues (`ZoneCard.tsx`) |
|---|---|---|---|---|
| **Zone 1: `ZONE_1_HIGH_BAY`** | `20` | `200` | `176px` | Header (`HIGH BAY RESERVE` + pallet/case counts, `207-226`), `grid-cols-2` Full/Partial pills (`229-242`), and SKU rows (`[ABC] SKU` + `Np (Nc)`, `263-289`) are cramped in `176px`. |
| **Zone 2: `ZONE_2_REPACKING`** | `340` | `200` | `176px` (`152px` inside station card `p-2.5`) | **Severe overflow:** Station header (`363-375`) places `station_code` + `OperatorBadge` (`ROBOT`/`WORKER`, `80-103`) + `StatusPill` (`REPACKING`, `WAITING_FOR_LU`, `BLOCKED_BY_RESERVE_CAPACITY`, `105-123`) in one `flex justify-between` row (~240–330px needed, overflows `152px`). `grid-cols-2` Order/Pallet (`378-413`) truncates barcodes in ~74px columns. |
| **Zone 3: `ZONE_3_SCP_RESERVE`** | `660` | `200` | `176px` | Header (`SCP RESERVE` + `GREEN`/`AMBER`/`CRIMSON` badge, `472-489`) and capacity sub-row (`100.0% Utilized` + `Inbound Res: N`, `515-518`) are tight in `152px–176px`. |
| **Zone 4: `ZONE_4_PICKING`** | `980` | `200` | `176px` (`152px` inside station card `p-2.5`) | **Same severe overflow as Zone 2:** Station header (`607-619`) overflows `152px` with `station_code` + `OperatorBadge` + `StatusPill`. `grid-cols-2` Order/Staging Due (`622-658`) truncates/wraps in ~74px columns. |
| **Zone 5: `ZONE_5_SHIPPING_BUFFER`** | `1290` | `90` | `66px` | **Severely crushed/clipped:** `90px` container leaves only `66px` for `SHIPPING BUFFER` + icon (`705-717`) and 2-column metric rows (`Completed Pallets`, `Shipped Cases`, `On-Time SLA`, `720-750`). |

### Recommended Zone & Corridor Widths
To fit every element cleanly without clipping or horizontal overflow:
- **Zone 1 (`ZONE_1_HIGH_BAY`):** `260px` (or `280px`)
- **Zone 2 (`ZONE_2_REPACKING`):** `340px` (gives `292px` inside station cards; also consider `flex-wrap gap-1` on station header `ZoneCard.tsx:363` & `607` so long statuses like `BLOCKED_BY_RESERVE_CAPACITY` wrap gracefully instead of overflowing)
- **Zone 3 (`ZONE_3_SCP_RESERVE`):** `260px` (or `280px`)
- **Zone 4 (`ZONE_4_PICKING`):** `340px`
- **Zone 5 (`ZONE_5_SHIPPING_BUFFER`):** `260px` (up from `90px`!)
- **Corridors A, B, C, D:** `150px–160px` each (up from `120px`/`110px`, giving room for `corridor-label` and `high-speed-flow-pill` `width={220}` in `TransitCorridor.tsx:132`).

---

## 4. SVG `viewBox` & Scroll Container Configuration (`WarehouseMap.tsx`)

### Current Configuration
- **Outer Container (`WarehouseMap.tsx:53`, `288`):**  
  `className="relative w-full h-full flex items-center justify-center bg-[#0B1120] overflow-hidden ..."` — `overflow-hidden` blocks all scrolling.
- **SVG Element (`WarehouseMap.tsx:56-59`, `350-355`):**  
  `viewBox="0 0 1400 700"` with `className="w-full h-full max-h-full max-w-full select-none"` and `preserveAspectRatio="xMidYMid meet"` — forces the entire `1400 x 700` coordinate space to shrink-to-fit the viewport instead of rendering at 1:1 / scrollable dimensions.
- **HUD Overlay (`WarehouseMap.tsx:291-347`):**  
  Positioned `absolute top-2 left-4 right-4` inside `warehouse-map-canvas`.

### How `viewBox` & Scroll Container Should Be Configured
1. **Compute `viewBox` Width Dynamically from Zone + Corridor Layout Constants:**  
   Define layout constants (e.g., `PADDING_X = 20`, `ZONE_WIDTHS`, `CORRIDOR_WIDTH = 160`, `CANVAS_HEIGHT = 700`):
   - `x` of each zone/corridor is the cumulative sum of preceding widths + `PADDING_X`.
   - `TOTAL_WIDTH = PADDING_X + sum(ZONE_WIDTHS) + 4 * CORRIDOR_WIDTH + PADDING_X`.
   - Example with `[260, 340, 260, 340, 260]` + `4 * 160` + `40` margin = `2140` -> `viewBox="0 0 2140 700"` (and update background `<rect width={TOTAL_WIDTH} height={CANVAS_HEIGHT} />` in both main and skeleton SVGs).
2. **Full Scrolling Across the Entire `viewBox`:**
   - Keep the outer `warehouse-map-canvas` div `relative w-full h-full bg-[#0B1120] overflow-hidden` so the `warehouse-status-hud` (`absolute top-2 left-4 right-4 z-10`) stays pinned/visible over the viewport.
   - Wrap the `<svg>` in an inner scroll container: `className="w-full h-full overflow-auto"` (with `pt-10` or top padding if needed so HUD doesn't cover zone headers).
   - Give the `<svg>` explicit pixel dimensions matching the `viewBox`: `width={TOTAL_WIDTH}` and `height={CANVAS_HEIGHT}` (with `className="block select-none shrink-0"` instead of `w-full h-full max-h-full max-w-full`), so the browser renders the full `viewBox` at 1:1 scale and provides horizontal/vertical scrollbars whenever the viewport is smaller than `TOTAL_WIDTH x CANVAS_HEIGHT`.
- **Test Impact:** `warehouse_sim/frontend/src/components/__tests__/WarehouseMap.test.tsx:288` currently asserts `expect(svg).toHaveAttribute('viewBox', '0 0 1400 700')` and will need to be updated to match the new computed `viewBox`.
