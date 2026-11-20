import { describe, it, expect } from 'vitest';
import {
  MIN_ROW_HEIGHT_PX,
  STAGE_LANE_ORDER,
  STAGE_VISUAL_META,
  computeOrderRowLayout,
  computeStageSegmentStyle,
  computeTimelineBounds,
  filterOrdersForDisplay,
  formatDuration,
  formatTimelineTime,
  getStageBarTestId,
  timeToPercent,
} from '../orderTimeline';
import type { OrderLifecycleStage, OrderTimelineItem } from '../../types/warehouse';

function makeOrder(overrides: Partial<OrderTimelineItem> = {}): OrderTimelineItem {
  return {
    pio_id: 'pio-1',
    pio_number: 'PIO-001',
    status: 'IN_PROGRESS',
    lifecycle_stage: 'PICKING',
    total_cases_required: 24,
    total_cases_picked: 12,
    sku_count: 3,
    target_station_code: 'PS-01',
    created_sim_time: 0,
    planned_start_time: 0,
    planned_finish_time: 120,
    latest_finish_time: 180,
    actual_start_time: 10,
    actual_finish_time: null,
    repacking_start_time: 10,
    repacking_end_time: 50,
    picking_start_time: 50,
    picking_end_time: null,
    shipped_sim_time: null,
    is_on_time: null,
    linked_rpo_count: 1,
    stages: [],
    ...overrides,
  };
}

describe('orderTimeline utilities', () => {
  it('STAGE_VISUAL_META defines styles for all 6 lifecycle stages', () => {
    const stages: OrderLifecycleStage[] = [
      'PLANNED',
      'REPACKING',
      'PICKING',
      'SHIPPING',
      'SHIPPED',
      'BLOCKED',
    ];
    for (const stage of stages) {
      const meta = STAGE_VISUAL_META[stage];
      expect(meta).toBeDefined();
      expect(meta.label.length).toBeGreaterThan(0);
      expect(meta.shortLabel.length).toBeGreaterThan(0);
      expect(meta.barClass.length).toBeGreaterThan(0);
      expect(meta.badgeClass.length).toBeGreaterThan(0);
      expect(meta.dotColor).toMatch(/^#/);
    }
  });

  describe('computeTimelineBounds', () => {
    it('guards empty orders at sim_time = 0 with a non-zero span and rounded ticks', () => {
      const bounds = computeTimelineBounds([], 0);
      expect(bounds.minTime).toBe(0);
      expect(bounds.maxTime).toBe(60);
      expect(bounds.span).toBe(60);
      expect(bounds.ticks).toEqual([0, 10, 20, 30, 40, 50, 60]);
      expect(Number.isNaN(bounds.span)).toBe(false);
    });

    it('guards all-zero timestamps across orders at t = 0', () => {
      const zeroOrder = makeOrder({
        created_sim_time: 0,
        planned_start_time: 0,
        planned_finish_time: 0,
        latest_finish_time: 0,
        actual_start_time: null,
        repacking_start_time: null,
        repacking_end_time: null,
        picking_start_time: null,
        stages: [
          { stage: 'PLANNED', status: 'ACTIVE', start_sim_time: 0, end_sim_time: 0, duration_s: 0 },
        ],
      });

      const bounds = computeTimelineBounds([zeroOrder], 0);
      expect(bounds.minTime).toBe(0);
      expect(bounds.maxTime).toBe(60);
      expect(bounds.span).toBeGreaterThanOrEqual(1);
      expect(timeToPercent(0, bounds)).toBe(0);
    });

    it('extends bounds to include future latest_finish_time and adds right padding', () => {
      const order = makeOrder({
        created_sim_time: 0,
        planned_start_time: 60,
        planned_finish_time: 600,
        latest_finish_time: 900,
        stages: [
          { stage: 'PLANNED', status: 'COMPLETED', start_sim_time: 0, end_sim_time: 60, duration_s: 60 },
          { stage: 'PICKING', status: 'ACTIVE', start_sim_time: 60, end_sim_time: null, duration_s: null },
        ],
      });

      const bounds = computeTimelineBounds([order], 120);
      expect(bounds.minTime).toBe(0);
      // 900 + 3% right padding = 927
      expect(bounds.maxTime).toBeCloseTo(927, 5);
      expect(bounds.span).toBeCloseTo(927, 5);
      expect(bounds.ticks.length).toBeGreaterThanOrEqual(5);
      expect(bounds.ticks.length).toBeLessThanOrEqual(8);
    });

    it('handles multi-hour spans without producing excessive ticks', () => {
      const order = makeOrder({
        created_sim_time: 0,
        planned_finish_time: 10800,
        latest_finish_time: 14400,
      });

      const bounds = computeTimelineBounds([order], 7200);
      expect(bounds.ticks.length).toBeGreaterThanOrEqual(4);
      expect(bounds.ticks.length).toBeLessThanOrEqual(8);
    });
  });

  describe('formatting and coordinate helpers', () => {
    it('formatTimelineTime formats HH:MM:SS and handles negative/non-finite inputs safely', () => {
      expect(formatTimelineTime(0)).toBe('00:00:00');
      expect(formatTimelineTime(65)).toBe('00:01:05');
      expect(formatTimelineTime(3661.9)).toBe('01:01:01');
      expect(formatTimelineTime(-45)).toBe('00:00:00');
      expect(formatTimelineTime(Number.NaN)).toBe('00:00:00');
      expect(formatTimelineTime(Number.POSITIVE_INFINITY)).toBe('00:00:00');
    });

    it('formatDuration formats nullish, seconds, minutes, and hours cleanly', () => {
      expect(formatDuration(null)).toBe('--');
      expect(formatDuration(undefined)).toBe('--');
      expect(formatDuration(Number.NaN)).toBe('--');
      expect(formatDuration(0)).toBe('0s');
      expect(formatDuration(42.3)).toBe('42s');
      expect(formatDuration(60)).toBe('1m 0s');
      expect(formatDuration(125)).toBe('2m 5s');
      expect(formatDuration(3600)).toBe('1h 0m');
      expect(formatDuration(5430)).toBe('1h 30m');
    });

    it('timeToPercent clamps values to [0, 100] and guards invalid inputs', () => {
      const bounds = { minTime: 100, maxTime: 300, span: 200, ticks: [100, 200, 300] };
      expect(timeToPercent(50, bounds)).toBe(0);
      expect(timeToPercent(100, bounds)).toBe(0);
      expect(timeToPercent(200, bounds)).toBe(50);
      expect(timeToPercent(300, bounds)).toBe(100);
      expect(timeToPercent(450, bounds)).toBe(100);
      expect(timeToPercent(Number.NaN, bounds)).toBe(0);

      // Even if a caller passes malformed zero-span bounds, timeToPercent never returns NaN
      const zeroBounds = { minTime: 0, maxTime: 0, span: 0, ticks: [0] };
      expect(timeToPercent(0, zeroBounds)).toBe(0);
    });
  });

  describe('computeStageSegmentStyle', () => {
    const bounds = { minTime: 0, maxTime: 200, span: 200, ticks: [0, 50, 100, 150, 200] };

    it('omits PENDING stages and stages with null start_sim_time', () => {
      expect(
        computeStageSegmentStyle(
          { stage: 'PICKING', status: 'PENDING', start_sim_time: null, end_sim_time: null, duration_s: null },
          bounds,
          100,
        ),
      ).toEqual({ visible: false });

      expect(
        computeStageSegmentStyle(
          { stage: 'PICKING', status: 'PENDING', start_sim_time: 50, end_sim_time: 80, duration_s: 30 },
          bounds,
          100,
        ),
      ).toEqual({ visible: false });

      expect(
        computeStageSegmentStyle(
          { stage: 'PICKING', status: 'ACTIVE', start_sim_time: null, end_sim_time: null, duration_s: null },
          bounds,
          100,
        ),
      ).toEqual({ visible: false });
    });

    it('assigns isZeroDuration and minWidthPx=6 for instantaneous transitions', () => {
      const zeroAtStart = computeStageSegmentStyle(
        { stage: 'PLANNED', status: 'COMPLETED', start_sim_time: 0, end_sim_time: 0, duration_s: 0 },
        bounds,
        0,
      );
      expect(zeroAtStart).toEqual({
        visible: true,
        leftPct: 0,
        widthPct: 0,
        isZeroDuration: true,
        minWidthPx: 6,
        startSimTime: 0,
        endSimTime: 0,
      });

      const zeroHandoff = computeStageSegmentStyle(
        { stage: 'SHIPPED', status: 'COMPLETED', start_sim_time: 100, end_sim_time: 100, duration_s: 0 },
        bounds,
        150,
      );
      expect(zeroHandoff).toEqual({
        visible: true,
        leftPct: 50,
        widthPct: 0,
        isZeroDuration: true,
        minWidthPx: 6,
        startSimTime: 100,
        endSimTime: 100,
      });
    });

    it('expands open-ended BLOCKED and ACTIVE stages to currentSimTime', () => {
      const blockedGeo = computeStageSegmentStyle(
        { stage: 'BLOCKED', status: 'BLOCKED', start_sim_time: 40, end_sim_time: null, duration_s: null },
        bounds,
        140,
      );
      expect(blockedGeo).toEqual({
        visible: true,
        leftPct: 20,
        widthPct: 50,
        isZeroDuration: false,
        minWidthPx: 4,
        startSimTime: 40,
        endSimTime: 140,
      });

      const activeGeo = computeStageSegmentStyle(
        { stage: 'PICKING', status: 'ACTIVE', start_sim_time: 100, end_sim_time: null, duration_s: null },
        bounds,
        150,
      );
      expect(activeGeo).toEqual({
        visible: true,
        leftPct: 50,
        widthPct: 25,
        isZeroDuration: false,
        minWidthPx: 4,
        startSimTime: 100,
        endSimTime: 150,
      });
    });

    it('computes completed stage geometry accurately', () => {
      const completed = computeStageSegmentStyle(
        { stage: 'REPACKING', status: 'COMPLETED', start_sim_time: 20, end_sim_time: 80, duration_s: 60 },
        bounds,
        150,
      );
      expect(completed).toEqual({
        visible: true,
        leftPct: 10,
        widthPct: 30,
        isZeroDuration: false,
        minWidthPx: 4,
        startSimTime: 20,
        endSimTime: 80,
      });
    });
  });

  describe('filterOrdersForDisplay', () => {
    const orders: OrderTimelineItem[] = [
      makeOrder({ pio_id: '1', pio_number: 'PIO-2026-001', target_station_code: 'PS-ROBOT-01' }),
      makeOrder({ pio_id: '2', pio_number: 'PIO-2026-002', target_station_code: 'PS-WORKER-02' }),
      makeOrder({ pio_id: '3', pio_number: 'PIO-2026-003', target_station_code: null }),
    ];

    it('returns all orders for blank search queries', () => {
      expect(filterOrdersForDisplay(orders, '')).toHaveLength(3);
      expect(filterOrdersForDisplay(orders, '   ')).toHaveLength(3);
    });

    it('matches trimmed case-insensitive query against pio_number and target_station_code', () => {
      expect(filterOrdersForDisplay(orders, '  pio-2026-002 ').map((o) => o.pio_id)).toEqual(['2']);
      expect(filterOrdersForDisplay(orders, 'robot-01').map((o) => o.pio_id)).toEqual(['1']);
      expect(filterOrdersForDisplay(orders, 'NONEXISTENT')).toEqual([]);
    });
  });

  describe('computeOrderRowLayout', () => {
    const bounds = { minTime: 0, maxTime: 240, span: 240, ticks: [0, 60, 120, 180, 240] };

    it('orders visible stages by STAGE_LANE_ORDER, excludes PENDING, and assigns non-overlapping sub-lanes', () => {
      expect(STAGE_LANE_ORDER).toEqual([
        'PLANNED',
        'REPACKING',
        'PICKING',
        'SHIPPING',
        'SHIPPED',
        'BLOCKED',
      ]);

      const outOfOrder = makeOrder({
        pio_id: 'pio-ordered',
        pio_number: 'PIO-001',
        stages: [
          { stage: 'BLOCKED', status: 'BLOCKED', start_sim_time: 75, end_sim_time: null, duration_s: null },
          { stage: 'SHIPPED', status: 'COMPLETED', start_sim_time: 140, end_sim_time: 160, duration_s: 20 },
          { stage: 'SHIPPING', status: 'PENDING', start_sim_time: null, end_sim_time: null, duration_s: null },
          { stage: 'PICKING', status: 'COMPLETED', start_sim_time: 50, end_sim_time: 120, duration_s: 70 },
          { stage: 'SHIPPING', status: 'COMPLETED', start_sim_time: 120, end_sim_time: 140, duration_s: 20 },
          { stage: 'REPACKING', status: 'COMPLETED', start_sim_time: 20, end_sim_time: 50, duration_s: 30 },
          { stage: 'PLANNED', status: 'COMPLETED', start_sim_time: 0, end_sim_time: 20, duration_s: 20 },
        ],
      });

      const layout = computeOrderRowLayout(outOfOrder, bounds, 160);

      expect(layout.laneCount).toBe(6);
      expect(layout.lanes.map((lane) => lane.stage.stage)).toEqual([
        'PLANNED',
        'REPACKING',
        'PICKING',
        'SHIPPING',
        'SHIPPED',
        'BLOCKED',
      ]);
      expect(layout.lanes.map((lane) => lane.laneIndex)).toEqual([0, 1, 2, 3, 4, 5]);

      for (let i = 1; i < layout.lanes.length; i++) {
        const prev = layout.lanes[i - 1];
        const next = layout.lanes[i];
        expect(next.topPx).toBeGreaterThanOrEqual(prev.topPx + prev.heightPx);
      }
    });

    it('assigns separate sub-lanes, unique keys, test IDs, and labels for multi-instance REPACKING, PICKING, and SHIPPING stages', () => {
      const multiInstanceOrder = makeOrder({
        pio_id: 'pio-multi',
        pio_number: 'PIO-001',
        stages: [
          {
            stage: 'PLANNED',
            status: 'COMPLETED',
            start_sim_time: 0,
            end_sim_time: 10,
            duration_s: 10,
          },
          {
            stage: 'REPACKING',
            status: 'COMPLETED',
            start_sim_time: 10,
            end_sim_time: 40,
            duration_s: 30,
            instance_id: 'RPO-000001',
            label: 'RPO-000001',
            entity_id: 'rpo-1',
            entity_code: 'RPO-000001',
          },
          {
            stage: 'REPACKING',
            status: 'ACTIVE',
            start_sim_time: 20,
            end_sim_time: null,
            duration_s: null,
            instance_id: 'RPO-000002',
            label: '  ',
            entity_id: 'rpo-2',
            entity_code: 'RPO-000002',
          },
          {
            stage: 'REPACKING',
            status: 'COMPLETED',
            start_sim_time: 30,
            end_sim_time: 55,
            duration_s: 25,
          },
          {
            stage: 'PICKING',
            status: 'COMPLETED',
            start_sim_time: 45,
            end_sim_time: 70,
            duration_s: 25,
          },
          {
            stage: 'PICKING',
            status: 'ACTIVE',
            start_sim_time: 70,
            end_sim_time: null,
            duration_s: null,
          },
          {
            stage: 'SHIPPING',
            status: 'COMPLETED',
            start_sim_time: 80,
            end_sim_time: 100,
            duration_s: 20,
            instance_id: 'TPO-000010',
            label: 'TPO-000010',
          },
          {
            stage: 'SHIPPING',
            status: 'ACTIVE',
            start_sim_time: 90,
            end_sim_time: null,
            duration_s: null,
            instance_id: 'TPO-000011',
            label: 'TPO-000011',
          },
        ],
      });

      const layout = computeOrderRowLayout(multiInstanceOrder, bounds, 120);
      expect(layout.laneCount).toBe(8);

      const reactKeys = layout.lanes.map((l) => l.reactKey);
      const testIds = layout.lanes.map((l) => l.testId);
      expect(new Set(reactKeys).size).toBe(8);
      expect(new Set(testIds).size).toBe(8);

      const repackingLanes = layout.lanes.filter((l) => l.stage.stage === 'REPACKING');
      expect(repackingLanes.map((l) => l.laneIndex)).toEqual([1, 2, 3]);
      expect(repackingLanes.map((l) => l.occurrenceIndex)).toEqual([0, 1, 2]);
      expect(repackingLanes.map((l) => l.stageInstanceCount)).toEqual([3, 3, 3]);
      expect(repackingLanes.map((l) => l.testId)).toEqual([
        'order-stage-bar-PIO-001-REPACKING-RPO-000001',
        'order-stage-bar-PIO-001-REPACKING-RPO-000002',
        'order-stage-bar-PIO-001-REPACKING-3',
      ]);
      expect(repackingLanes.map((l) => l.barLabel)).toEqual([
        'RPO-000001',
        'RPO-000002',
        'Repack',
      ]);

      const pickingLanes = layout.lanes.filter((l) => l.stage.stage === 'PICKING');
      expect(pickingLanes.map((l) => l.testId)).toEqual([
        'order-stage-bar-PIO-001-PICKING-1',
        'order-stage-bar-PIO-001-PICKING-2',
      ]);
      expect(pickingLanes.map((l) => l.barLabel)).toEqual(['Pick', 'Pick']);

      const shippingLanes = layout.lanes.filter((l) => l.stage.stage === 'SHIPPING');
      expect(shippingLanes.map((l) => l.testId)).toEqual([
        'order-stage-bar-PIO-001-SHIPPING-TPO-000010',
        'order-stage-bar-PIO-001-SHIPPING-TPO-000011',
      ]);

      for (let i = 1; i < layout.lanes.length; i++) {
        expect(layout.lanes[i].topPx).toBeGreaterThanOrEqual(
          layout.lanes[i - 1].topPx + layout.lanes[i - 1].heightPx,
        );
      }
    });

    it('preserves legacy single-instance data-testid even when instance_id is present', () => {
      const singleInstanceWithId = makeOrder({
        pio_number: 'PIO-001',
        stages: [
          {
            stage: 'REPACKING',
            status: 'COMPLETED',
            start_sim_time: 10,
            end_sim_time: 40,
            duration_s: 30,
            instance_id: 'RPO-000001',
            label: 'RPO-000001',
          },
        ],
      });

      const layout = computeOrderRowLayout(singleInstanceWithId, bounds, 100);
      expect(layout.laneCount).toBe(1);
      expect(layout.lanes[0].testId).toBe('order-stage-bar-PIO-001-REPACKING');
      expect(layout.lanes[0].barLabel).toBe('RPO-000001');
      expect(
        getStageBarTestId('PIO-001', singleInstanceWithId.stages[0], 0, 1),
      ).toBe('order-stage-bar-PIO-001-REPACKING');
      expect(
        getStageBarTestId('PIO-001', singleInstanceWithId.stages[0], 0, 2),
      ).toBe('order-stage-bar-PIO-001-REPACKING-RPO-000001');
    });

    it('guards duplicate instance_ids in malformed inputs without React key or testId collisions', () => {
      const duplicateIdOrder = makeOrder({
        pio_id: 'pio-dup',
        pio_number: 'PIO-009',
        stages: [
          {
            stage: 'REPACKING',
            status: 'COMPLETED',
            start_sim_time: 10,
            end_sim_time: 20,
            duration_s: 10,
            instance_id: 'RPO-DUP',
          },
          {
            stage: 'REPACKING',
            status: 'COMPLETED',
            start_sim_time: 20,
            end_sim_time: 30,
            duration_s: 10,
            instance_id: 'RPO-DUP',
          },
        ],
      });

      const layout = computeOrderRowLayout(duplicateIdOrder, bounds, 50);
      expect(layout.laneCount).toBe(2);
      expect(new Set(layout.lanes.map((l) => l.reactKey)).size).toBe(2);
      expect(new Set(layout.lanes.map((l) => l.testId)).size).toBe(2);
    });

    it('scales rowHeightPx monotonically with laneCount and enforces MIN_ROW_HEIGHT_PX for 0 or 1 lanes', () => {
      const zeroLaneOrder = makeOrder({ stages: [] });
      const oneLaneOrder = makeOrder({
        stages: [{ stage: 'PLANNED', status: 'COMPLETED', start_sim_time: 0, end_sim_time: 10, duration_s: 10 }],
      });
      const twoLaneOrder = makeOrder({
        stages: [
          { stage: 'PLANNED', status: 'COMPLETED', start_sim_time: 0, end_sim_time: 10, duration_s: 10 },
          { stage: 'PICKING', status: 'ACTIVE', start_sim_time: 10, end_sim_time: null, duration_s: null },
        ],
      });
      const threeLaneOrder = makeOrder({
        stages: [
          { stage: 'PLANNED', status: 'COMPLETED', start_sim_time: 0, end_sim_time: 10, duration_s: 10 },
          { stage: 'REPACKING', status: 'COMPLETED', start_sim_time: 10, end_sim_time: 30, duration_s: 20 },
          { stage: 'PICKING', status: 'ACTIVE', start_sim_time: 30, end_sim_time: null, duration_s: null },
        ],
      });
      const fourLaneOrder = makeOrder({
        stages: [
          { stage: 'PLANNED', status: 'COMPLETED', start_sim_time: 0, end_sim_time: 10, duration_s: 10 },
          { stage: 'REPACKING', status: 'COMPLETED', start_sim_time: 10, end_sim_time: 30, duration_s: 20 },
          { stage: 'PICKING', status: 'COMPLETED', start_sim_time: 30, end_sim_time: 60, duration_s: 30 },
          { stage: 'SHIPPING', status: 'ACTIVE', start_sim_time: 60, end_sim_time: null, duration_s: null },
        ],
      });

      const h0 = computeOrderRowLayout(zeroLaneOrder, bounds, 100);
      const h1 = computeOrderRowLayout(oneLaneOrder, bounds, 100);
      const h2 = computeOrderRowLayout(twoLaneOrder, bounds, 100);
      const h3 = computeOrderRowLayout(threeLaneOrder, bounds, 100);
      const h4 = computeOrderRowLayout(fourLaneOrder, bounds, 100);

      expect(h0.laneCount).toBe(0);
      expect(h0.rowHeightPx).toBe(MIN_ROW_HEIGHT_PX);
      expect(h1.laneCount).toBe(1);
      expect(h1.rowHeightPx).toBe(MIN_ROW_HEIGHT_PX);
      expect(h2.rowHeightPx).toBeGreaterThan(h1.rowHeightPx);
      expect(h3.rowHeightPx).toBeGreaterThan(h2.rowHeightPx);
      expect(h4.rowHeightPx).toBeGreaterThan(h3.rowHeightPx);
    });
  });
});
