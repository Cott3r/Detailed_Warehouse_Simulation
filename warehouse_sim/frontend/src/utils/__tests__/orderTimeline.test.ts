import { describe, it, expect } from 'vitest';
import {
  STAGE_VISUAL_META,
  computeStageSegmentStyle,
  computeTimelineBounds,
  filterOrdersForDisplay,
  formatDuration,
  formatTimelineTime,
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
});
