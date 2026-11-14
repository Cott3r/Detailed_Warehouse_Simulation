---
phase: 4
plan: "02"
wave: 2
depends_on: ["01"]
files_modified:
  - warehouse_sim/frontend/src/components/OrderGeneratorModal.tsx
  - warehouse_sim/frontend/src/components/__tests__/OrderGeneratorModal.test.tsx
autonomous: true
gap_closure: false
must_haves:
  truths:
    - "OrderGeneratorModal renders only when isOrderModalOpen is true."
    - "Modal provides dual slider and numeric inputs for count, avg_items_needed, simultaneous_items_picked, and avg_cases_per_item."
    - "Form submits runtime parameter overrides to generateOrders action in useSimStore."
    - "Backend errors are displayed inside the modal without unmounting it."
    - "Modal provides dismissibility via backdrop click, Close button, and Escape key."
  artifacts:
    - "warehouse_sim/frontend/src/components/OrderGeneratorModal.tsx"
    - "warehouse_sim/frontend/src/components/__tests__/OrderGeneratorModal.test.tsx"
---

# Plan 4.02: On-Demand Order Generator Modal (`OrderGeneratorModal.tsx`)

## Objective
Implement `OrderGeneratorModal.tsx` allowing simulation engineers to dynamically configure and trigger PIO wave generation with runtime overrides (`count`, `avg_items_needed`, `simultaneous_items_picked`, `avg_cases_per_item`), interactive form validation, in-modal error handling, and generation confirmation.

## Context
Load these files for context:
- .gsd/SPEC.md
- .gsd/ROADMAP.md
- .gsd/phases/4/RESEARCH.md
- warehouse_sim/backend/schemas.py
- warehouse_sim/frontend/src/types/warehouse.ts
- warehouse_sim/frontend/src/store/useSimStore.ts
- Documentation/07_React_Frontend_and_Visualization.md

Key Architecture Decisions:
- **Parameter Bounds:** Validated according to backend `schemas.py:65-72`: `count` integer in `[1, 50]` (default 5), `avg_items_needed` float in `[1.0, 20.0]` (default 4.0), `simultaneous_items_picked` integer in `[1, 8]` (default 2), and `avg_cases_per_item` float in `[1.0, 20.0]` (default 3.0).
- **In-Modal Error Containment:** On submission failure (e.g. HTTP 422 or High Bay stockout), display an actionable alert banner within the modal dialog. Do not close the modal, allowing users to modify parameters and retry.
- **Immediate State Reflection:** On successful generation, `useSimStore.generateOrders` updates `snapshot` and `fetchTimeline` refreshes timeline telemetry, immediately updating the Digital Twin dashboard.

## Tasks

<task type="auto">
  <name>Implement OrderGeneratorModal Component</name>
  <files>
    warehouse_sim/frontend/src/components/OrderGeneratorModal.tsx
  </files>
  <action>
    Create `warehouse_sim/frontend/src/components/OrderGeneratorModal.tsx`:
    1. Hook into Zustand store: `isOrderModalOpen`, `setOrderModalOpen`, `generateOrders`.
    2. Guard: if `!isOrderModalOpen`, return `null`.
    3. Render modal container with backdrop (`bg-black/70 backdrop-blur-sm fixed inset-0 z-50 flex items-center justify-center p-4`):
       - Card dialog: `bg-slate-900 border border-slate-700/80 rounded-xl shadow-2xl max-w-lg w-full flex flex-col overflow-hidden text-slate-100`.
       - Header:
         - Title: "Generate Picking Orders (PIO Batch)" with `Boxes` or `PlusCircle` icon.
         - Subtitle: "Configure stochastic arrival and line composition overrides for the next wave."
         - Close button: `X` icon with `aria-label="Close modal"` calling `setOrderModalOpen(false)`.
    4. Controlled form fields with synchronized dual range slider and number input:
       - `count`: integer `1..50` (step 1, default `5`). Label: "Order Count (PIOs)".
       - `avg_items_needed`: float `1.0..20.0` (step 0.5, default `4.0`). Label: "Avg SKUs per Order".
       - `simultaneous_items_picked`: integer `1..8` (step 1, default `2`). Label: "Simultaneous Items Picked".
       - `avg_cases_per_item`: float `1.0..20.0` (step 0.5, default `3.0`). Label: "Avg Cases per SKU".
       - "Reset to Defaults" button restoring initial values.
    5. Local state & submission:
       - `isSubmitting: boolean`, `errorMessage: string | null`, `successResult: { count: number; pioNumbers: string[] } | null`.
       - `onSubmit`:
         - Prevent default. Clear previous error/success. Set `isSubmitting = true`.
         - Call `await generateOrders({ count, avg_items_needed, simultaneous_items_picked, avg_cases_per_item })`.
         - On success: set `successResult: { count: res.generated_count, pioNumbers: res.pio_numbers }`, `isSubmitting = false`.
         - On error: set `errorMessage = err.message`, `isSubmitting = false`.
    6. Modal Views:
       - If `errorMessage`: render `AlertTriangle` banner with message.
       - If `successResult`: render success badge summary with list of generated PIO numbers, and a "Done" button calling `setOrderModalOpen(false)`.
       - Action buttons: "Cancel" (calls `setOrderModalOpen(false)`) and "Generate Wave" (shows `Loader2` spinner when `isSubmitting`).
    7. Keyboard accessibility: Escape key listener calls `setOrderModalOpen(false)`.
    AVOID: closing the modal when generation fails.
    USE: Tailwind CSS dark industrial classes consistent with `ControlHeader.tsx`.
  </action>
  <verify>
    cd warehouse_sim/frontend && ./node_modules/.bin/tsc --noEmit
  </verify>
  <done>
    OrderGeneratorModal.tsx compiles cleanly with zero TypeScript errors.
  </done>
</task>

<task type="auto">
  <name>Create Vitest Unit Tests for OrderGeneratorModal</name>
  <files>
    warehouse_sim/frontend/src/components/__tests__/OrderGeneratorModal.test.tsx
  </files>
  <action>
    Create `warehouse_sim/frontend/src/components/__tests__/OrderGeneratorModal.test.tsx` using `@testing-library/react`:
    1. `test_modal_hidden_when_closed`: asserts `queryByText(/generate picking orders/i)` is null when `isOrderModalOpen: false`.
    2. `test_modal_renders_with_defaults_when_open`: opens modal, asserts default values for all 4 inputs (`count=5`, `avg_items_needed=4`, `simultaneous_items_picked=2`, `avg_cases_per_item=3`).
    3. `test_numeric_and_slider_synchronization`: changes input values and asserts state update.
    4. `test_successful_submission`: mocks `generateOrders` resolving `{ generated_count: 3, pio_numbers: ['PIO-0001', 'PIO-0002', 'PIO-0003'], snapshot: ... }`, submits form, verifies `generateOrders` was called with right arguments, and success view displays PIO badges.
    5. `test_submission_failure_displays_error_in_modal`: mocks `generateOrders` rejecting with error, submits form, verifies error message is displayed and modal remains open.
    6. `test_modal_dismissal`: tests clicking Cancel, clicking Close button, clicking backdrop, and pressing Escape key invokes `setOrderModalOpen(false)`.
    AVOID: unmocked network requests; isolate with Zustand state setup.
    USE: `@testing-library/user-event` or `fireEvent`.
  </action>
  <verify>
    cd warehouse_sim/frontend && ./node_modules/.bin/vitest run src/components/__tests__/OrderGeneratorModal.test.tsx
  </verify>
  <done>
    All OrderGeneratorModal tests pass, confirming form controls, validation, submission, error handling, and dismissal.
  </done>
</task>

## Must-Haves
After all tasks complete, verify:
- [ ] `OrderGeneratorModal` displays form controls conforming to `GenerateOrdersRequest` schema bounds.
- [ ] Submitting form dispatches runtime overrides through `useSimStore.generateOrders`.
- [ ] Backend errors render inside modal without closing it.
- [ ] Modal can be closed via Close button, Cancel button, backdrop click, or Escape key.
- [ ] All unit tests pass with zero TypeScript errors.

## Success Criteria
- [ ] All tasks verified passing
- [ ] Must-haves confirmed
- [ ] No regressions in existing frontend tests
