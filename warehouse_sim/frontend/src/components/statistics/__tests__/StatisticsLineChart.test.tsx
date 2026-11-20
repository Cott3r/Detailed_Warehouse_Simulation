import React, { useState } from 'react';
import { fireEvent, render, screen, within } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import type { TimelineEventMarker, TimelinePoint } from '../../../types/warehouse';
import { getSkuColor } from '../../../utils/statistics';
import { SkuFilterBar } from '../SkuFilterBar';
import {
  StatisticsLineChart,
  type StatisticsSeriesConfig,
} from '../StatisticsLineChart';

function makePoint(
  simTime: number,
  overrides: Partial<TimelinePoint> = {},
): TimelinePoint {
  return {
    sim_time: simTime,
    scp_reserve_trays: 0,
    scp_reserve_utilization_pct: 0,
    hours_of_supply: 0,
    high_bay_pallets_total: 0,
    high_bay_pallets_by_item: {},
    scp_reserve_cases_total: 0,
    scp_reserve_cases_by_item: {},
    active_repacking_stations: 0,
    active_tpos: 0,
    active_picking_stations: 0,
    ...overrides,
  };
}

function mockPlotRect(
  plotEl: HTMLElement,
  rect: Partial<DOMRect> = {},
): void {
  const fullRect: DOMRect = {
    x: 0,
    y: 0,
    left: 0,
    top: 0,
    width: 400,
    height: 220,
    right: 400,
    bottom: 220,
    toJSON: () => ({}),
    ...rect,
  };
  vi.spyOn(plotEl, 'getBoundingClientRect').mockReturnValue(fullRect);
}

describe('StatisticsLineChart', () => {
  const sampleSeries: TimelinePoint[] = [
    makePoint(0, {
      high_bay_pallets_total: 10,
      high_bay_pallets_by_item: { 'SKU-1001': 6, 'SKU-1002': 4 },
    }),
    makePoint(60, {
      high_bay_pallets_total: 12,
      high_bay_pallets_by_item: { 'SKU-1001': 7, 'SKU-1002': 5 },
    }),
    makePoint(120, {
      high_bay_pallets_total: 8,
      high_bay_pallets_by_item: { 'SKU-1001': 5, 'SKU-1002': 3 },
    }),
  ];

  const baseConfigs: StatisticsSeriesConfig[] = [
    {
      id: 'total',
      label: 'Total Pallets',
      color: '#38bdf8',
      visible: true,
      areaFill: true,
      currentValue: 8,
      getValue: (pt) => pt.high_bay_pallets_total ?? 0,
    },
    {
      id: 'sku-1001',
      label: 'SKU-1001',
      color: '#34d399',
      visible: true,
      currentValue: 5,
      getValue: (pt) => pt.high_bay_pallets_by_item?.['SKU-1001'] ?? 0,
    },
    {
      id: 'sku-1002',
      label: 'SKU-1002',
      color: '#f59e0b',
      visible: false,
      currentValue: 3,
      getValue: (pt) => pt.high_bay_pallets_by_item?.['SKU-1002'] ?? 0,
    },
  ];

  const sampleMarkers: TimelineEventMarker[] = [
    {
      sim_time: 60,
      marker_type: 'CHECKPOINT',
      label: 'CP-1 Manual',
    },
    {
      sim_time: 90,
      marker_type: 'PIO_WAVE',
      label: 'Wave 2',
    },
    {
      sim_time: 105,
      marker_type: 'CAPACITY_BOTTLENECK',
      label: 'Reserve Saturated',
    },
  ];

  it('renders multi-series SVG paths, integer Y-ticks, HH:MM:SS X-ticks, markers, and LIVE cursor', () => {
    render(
      <StatisticsLineChart
        testId="hb-chart"
        title="High Bay Reserve Pallets"
        subtitle="Per SKU and Total"
        unitLabel="plt"
        series={sampleSeries}
        minSimTime={0}
        maxSimTime={120}
        activeTime={120}
        mode="LIVE"
        seriesConfigs={baseConfigs}
        markers={sampleMarkers}
      />,
    );

    expect(screen.getByText('High Bay Reserve Pallets')).toBeTruthy();
    expect(screen.getByText('Per SKU and Total')).toBeTruthy();
    expect(screen.getByTestId('hb-chart-mode-badge').textContent).toContain(
      'LIVE 00:02:00',
    );

    const cursor = screen.getByTestId('hb-chart-cursor');
    expect(cursor.getAttribute('data-mode')).toBe('LIVE');
    expect(cursor.style.left).toBe('100%');

    // Integer Y-axis ticks (no fractional ticks)
    const yAxis = screen.getByTestId('hb-chart-y-axis');
    const yLabels = Array.from(yAxis.querySelectorAll('span')).map(
      (el) => el.textContent ?? '',
    );
    expect(yLabels.length).toBeGreaterThanOrEqual(2);
    for (const label of yLabels) {
      expect(label).toMatch(/^\d+$/);
    }

    // HH:MM:SS X-axis ticks
    const xAxis = screen.getByTestId('hb-chart-x-axis');
    expect(within(xAxis).getByText('00:00:00')).toBeTruthy();
    expect(within(xAxis).getByText('00:01:00')).toBeTruthy();
    expect(within(xAxis).getByText('00:02:00')).toBeTruthy();

    // SVG paths for visible series only
    const totalPath = screen.getByTestId('hb-chart-line-total');
    const sku1Path = screen.getByTestId('hb-chart-line-sku-1001');
    expect(totalPath.getAttribute('d')).toContain('M ');
    expect(totalPath.getAttribute('d')).not.toContain('NaN');
    expect(sku1Path.getAttribute('d')).not.toContain('NaN');
    expect(screen.getByTestId('hb-chart-area-total')).toBeTruthy();
    expect(screen.queryByTestId('hb-chart-line-sku-1002')).toBeNull();

    // Event markers
    expect(
      screen.getByTestId('hb-chart-marker-checkpoint-0').getAttribute('title'),
    ).toBe('CP-1 Manual');
    expect(
      screen.getByTestId('hb-chart-marker-pio_wave-1').getAttribute('title'),
    ).toBe('Wave 2');
    expect(
      screen
        .getByTestId('hb-chart-marker-capacity_bottleneck-2')
        .getAttribute('title'),
    ).toBe('Reserve Saturated');
  });

  it('toggles series visibility and aria-pressed state when clicking legend buttons', () => {
    const onToggle = vi.fn();

    const StatefulWrapper: React.FC = () => {
      const [visibleMap, setVisibleMap] = useState<Record<string, boolean>>({
        total: true,
        'sku-1001': true,
        'sku-1002': false,
      });
      const configs = baseConfigs.map((cfg) => ({
        ...cfg,
        visible: visibleMap[cfg.id] ?? cfg.visible,
      }));
      return (
        <StatisticsLineChart
          testId="toggle-chart"
          title="Toggle Test"
          unitLabel="plt"
          series={sampleSeries}
          minSimTime={0}
          maxSimTime={120}
          activeTime={120}
          mode="LIVE"
          seriesConfigs={configs}
          onToggleSeries={(id) => {
            onToggle(id);
            setVisibleMap((prev) => ({ ...prev, [id]: !prev[id] }));
          }}
        />
      );
    };

    render(<StatefulWrapper />);

    const sku1Btn = screen.getByTestId('toggle-chart-legend-sku-1001');
    const sku2Btn = screen.getByTestId('toggle-chart-legend-sku-1002');
    expect(sku1Btn.getAttribute('aria-pressed')).toBe('true');
    expect(sku2Btn.getAttribute('aria-pressed')).toBe('false');
    expect(screen.getByTestId('toggle-chart-line-sku-1001')).toBeTruthy();
    expect(screen.queryByTestId('toggle-chart-line-sku-1002')).toBeNull();

    // Toggle SKU-1001 off
    fireEvent.click(sku1Btn);
    expect(onToggle).toHaveBeenCalledWith('sku-1001');
    expect(sku1Btn.getAttribute('aria-pressed')).toBe('false');
    expect(screen.queryByTestId('toggle-chart-line-sku-1001')).toBeNull();

    // Toggle SKU-1002 on
    fireEvent.click(sku2Btn);
    expect(onToggle).toHaveBeenCalledWith('sku-1002');
    expect(sku2Btn.getAttribute('aria-pressed')).toBe('true');
    expect(screen.getByTestId('toggle-chart-line-sku-1002')).toBeTruthy();
  });

  it('displays hover crosshair and tooltip at exact sim_time and clears on mouseLeave', () => {
    render(
      <StatisticsLineChart
        testId="hover-chart"
        title="Hover Inspection"
        unitLabel="plt"
        series={sampleSeries}
        minSimTime={0}
        maxSimTime={120}
        activeTime={120}
        mode="LIVE"
        seriesConfigs={baseConfigs}
      />,
    );

    const plot = screen.getByTestId('hover-chart-plot');
    mockPlotRect(plot, { left: 0, width: 400, right: 400 });

    // clientX = 200 => midpoint t = 60 (00:01:00)
    fireEvent.mouseMove(plot, { clientX: 200, clientY: 100 });

    const tooltip = screen.getByTestId('hover-chart-tooltip');
    expect(within(tooltip).getByText('00:01:00')).toBeTruthy();
    expect(within(tooltip).getByText('Total Pallets')).toBeTruthy();
    expect(within(tooltip).getByText('12 plt')).toBeTruthy();
    expect(within(tooltip).getByText('SKU-1001')).toBeTruthy();
    expect(within(tooltip).getByText('7 plt')).toBeTruthy();
    // Hidden series must be omitted from tooltip and hover dots
    expect(within(tooltip).queryByText('SKU-1002')).toBeNull();
    expect(screen.getByTestId('hover-chart-crosshair')).toBeTruthy();
    expect(screen.getByTestId('hover-chart-hover-dot-total')).toBeTruthy();
    expect(screen.queryByTestId('hover-chart-hover-dot-sku-1002')).toBeNull();
    expect(tooltip.style.left).toContain('50%');

    // Near right edge (clientX = 390 => t = 120 => hoverPct = 100 > 65) flips tooltip leftwards via `right`
    fireEvent.mouseMove(plot, { clientX: 390, clientY: 100 });
    const flippedTooltip = screen.getByTestId('hover-chart-tooltip');
    expect(within(flippedTooltip).getByText('00:02:00')).toBeTruthy();
    expect(within(flippedTooltip).getByText('8 plt')).toBeTruthy();
    expect(flippedTooltip.style.right).not.toBe('');
    expect(flippedTooltip.style.left).toBe('');

    // Mouse leave clears crosshair & tooltip
    fireEvent.mouseLeave(plot);
    expect(screen.queryByTestId('hover-chart-tooltip')).toBeNull();
    expect(screen.queryByTestId('hover-chart-crosshair')).toBeNull();
  });

  it('guards against zero-width plot bounds in jsdom without producing NaN', () => {
    render(
      <StatisticsLineChart
        testId="zero-rect-chart"
        title="Zero Width Guard"
        unitLabel="plt"
        series={sampleSeries}
        minSimTime={0}
        maxSimTime={120}
        activeTime={120}
        mode="LIVE"
        seriesConfigs={baseConfigs}
      />,
    );

    const plot = screen.getByTestId('zero-rect-chart-plot');
    // Unmocked jsdom getBoundingClientRect() returns width: 0
    fireEvent.mouseMove(plot, { clientX: 200, clientY: 50 });

    const tooltip = screen.getByTestId('zero-rect-chart-tooltip');
    expect(within(tooltip).getByText('00:00:00')).toBeTruthy();
    expect(within(tooltip).getByText('10 plt')).toBeTruthy();
    const crosshair = screen.getByTestId('zero-rect-chart-crosshair');
    expect(crosshair.style.left).toBe('0%');
    expect(crosshair.style.left).not.toContain('NaN');
  });

  it('invokes onScrubTime with nearest sim_time when plot is clicked', () => {
    const onScrubTime = vi.fn();

    render(
      <StatisticsLineChart
        testId="scrub-chart"
        title="Click to Scrub"
        unitLabel="plt"
        series={sampleSeries}
        minSimTime={0}
        maxSimTime={120}
        activeTime={120}
        mode="LIVE"
        seriesConfigs={baseConfigs}
        onScrubTime={onScrubTime}
      />,
    );

    const plot = screen.getByTestId('scrub-chart-plot');
    mockPlotRect(plot, { left: 0, width: 400, right: 400 });

    fireEvent.click(plot, { clientX: 200, clientY: 80 });
    expect(onScrubTime).toHaveBeenCalledTimes(1);
    expect(onScrubTime).toHaveBeenCalledWith(60);
  });

  it('renders REPLAY mode badge and dashed replay cursor', () => {
    render(
      <StatisticsLineChart
        testId="replay-chart"
        title="Active Stations & TPOs"
        unitLabel="active"
        series={sampleSeries}
        minSimTime={0}
        maxSimTime={120}
        activeTime={90}
        mode="REPLAY"
        seriesConfigs={baseConfigs}
      />,
    );

    const badge = screen.getByTestId('replay-chart-mode-badge');
    expect(badge.textContent).toContain('REPLAY 00:01:30');

    const cursor = screen.getByTestId('replay-chart-cursor');
    expect(cursor.getAttribute('data-mode')).toBe('REPLAY');
    expect(cursor.className).toContain('border-dashed');
    expect(cursor.style.left).toBe('75%');
  });

  it('renders empty state cleanly when series is empty', () => {
    render(
      <StatisticsLineChart
        testId="empty-chart"
        title="Empty Series"
        unitLabel="cs"
        series={[]}
        minSimTime={0}
        maxSimTime={0}
        activeTime={0}
        mode="LIVE"
        seriesConfigs={baseConfigs}
      />,
    );

    const emptyBox = screen.getByTestId('empty-chart-empty');
    expect(emptyBox.textContent).toContain(
      'No telemetry samples recorded yet for this state.',
    );
    expect(screen.queryByTestId('empty-chart-svg')).toBeNull();
  });

  it('handles single-point t=0 genesis state with circular dot marker and zero NaNs', () => {
    const singlePoint = [
      makePoint(0, {
        high_bay_pallets_total: 4,
        high_bay_pallets_by_item: { 'SKU-1001': 4 },
      }),
    ];

    render(
      <StatisticsLineChart
        testId="single-chart"
        title="Genesis State"
        unitLabel="plt"
        series={singlePoint}
        minSimTime={0}
        maxSimTime={0}
        activeTime={0}
        mode="LIVE"
        seriesConfigs={baseConfigs}
      />,
    );

    const dotTotal = screen.getByTestId('single-chart-single-point-total');
    const dotSku1 = screen.getByTestId('single-chart-single-point-sku-1001');
    expect(dotTotal.style.left).toBe('0%');
    expect(dotTotal.style.top).not.toContain('NaN');
    expect(dotSku1.style.left).toBe('0%');
    expect(
      screen.queryByTestId('single-chart-single-point-sku-1002'),
    ).toBeNull();

    const linePath = screen.getByTestId('single-chart-line-total');
    const dAttr = linePath.getAttribute('d') ?? '';
    expect(dAttr.startsWith('M ')).toBe(true);
    expect(dAttr).not.toContain('NaN');
  });

  it('clamps all-zero Y values to clean integer ticks 0 and 1 (never 0.5 or 0.25)', () => {
    const zeroSeries = [
      makePoint(0, { active_tpos: 0 }),
      makePoint(60, { active_tpos: 0 }),
    ];

    const zeroConfigs: StatisticsSeriesConfig[] = [
      {
        id: 'tpos',
        label: 'Active TPOs',
        color: '#2dd4bf',
        visible: true,
        currentValue: 0,
        getValue: (pt) => pt.active_tpos ?? 0,
      },
    ];

    render(
      <StatisticsLineChart
        testId="all-zero-chart"
        title="All Zero"
        unitLabel="active"
        series={zeroSeries}
        minSimTime={0}
        maxSimTime={60}
        activeTime={60}
        mode="LIVE"
        seriesConfigs={zeroConfigs}
      />,
    );

    const yAxis = screen.getByTestId('all-zero-chart-y-axis');
    const tickTexts = Array.from(yAxis.querySelectorAll('span')).map(
      (el) => el.textContent,
    );
    expect(tickTexts).toEqual(['1', '0']);
    expect(tickTexts).not.toContain('0.5');
    expect(tickTexts).not.toContain('0.25');
  });

  it('supports compact legend with >10 SKUs + headerExtra and handles all-hidden series gracefully', () => {
    const skuKeys = Array.from({ length: 11 }, (_, idx) => `SKU-HT-${101 + idx}`);
    const multiSeries = [
      makePoint(0, {
        scp_reserve_cases_total: 22,
        scp_reserve_cases_by_item: Object.fromEntries(skuKeys.map((k) => [k, 2])),
      }),
      makePoint(60, {
        scp_reserve_cases_total: 33,
        scp_reserve_cases_by_item: Object.fromEntries(skuKeys.map((k) => [k, 3])),
      }),
    ];

    const InteractiveHighThroughput: React.FC = () => {
      const [selected, setSelected] = useState<Set<string>>(
        new Set(['SKU-HT-101', 'SKU-HT-102']),
      );
      const [showTotal, setShowTotal] = useState(true);

      const configs: StatisticsSeriesConfig[] = [
        {
          id: 'total',
          label: 'Total Cases',
          color: '#34d399',
          visible: showTotal,
          areaFill: true,
          currentValue: 33,
          getValue: (pt) => pt.scp_reserve_cases_total ?? 0,
        },
        ...skuKeys.map((key, idx) => ({
          id: `sku-${key}`,
          label: key,
          color: getSkuColor(idx),
          visible: selected.has(key),
          currentValue: 3,
          getValue: (pt: TimelinePoint) =>
            pt.scp_reserve_cases_by_item?.[key] ?? 0,
        })),
      ];

      return (
        <StatisticsLineChart
          testId="compact-chart"
          title="SCP Picking Reserve Cases"
          unitLabel="cs"
          series={multiSeries}
          minSimTime={0}
          maxSimTime={60}
          activeTime={60}
          mode="LIVE"
          seriesConfigs={configs}
          headerExtra={
            <SkuFilterBar
              testId="compact-filter"
              itemKeys={skuKeys}
              selectedKeys={selected}
              showTotal={showTotal}
              currentByItem={Object.fromEntries(skuKeys.map((k) => [k, 3]))}
              unitLabel="cs"
              totalValue={33}
              getColorForKey={(_, idx) => getSkuColor(idx)}
              onToggleTotal={() => setShowTotal((v) => !v)}
              onToggleItem={(key) =>
                setSelected((prev) => {
                  const next = new Set(prev);
                  if (next.has(key)) next.delete(key);
                  else next.add(key);
                  return next;
                })
              }
              onSelectAll={() => setSelected(new Set(skuKeys))}
              onSelectNonZero={() => setSelected(new Set(skuKeys))}
              onSelectTop5={() => setSelected(new Set(skuKeys.slice(0, 5)))}
              onClearItems={() => setSelected(new Set())}
            />
          }
        />
      );
    };

    render(<InteractiveHighThroughput />);

    const legend = screen.getByTestId('compact-chart-legend');
    expect(within(legend).getByText('+9 hidden')).toBeTruthy();
    expect(screen.getByTestId('compact-chart-line-total')).toBeTruthy();
    expect(screen.getByTestId('compact-chart-line-sku-SKU-HT-101')).toBeTruthy();
    expect(screen.queryByTestId('compact-chart-line-sku-SKU-HT-111')).toBeNull();

    // Clear SKUs and toggle Total off => all series hidden
    fireEvent.click(screen.getByTestId('compact-filter-preset-clear'));
    fireEvent.click(screen.getByTestId('compact-filter-total-toggle'));

    expect(
      within(legend).getByText(
        'All series hidden — enable Total or SKUs above to inspect trends.',
      ),
    ).toBeTruthy();
    // Y-axis does not collapse when all series are hidden
    const yAxis = screen.getByTestId('compact-chart-y-axis');
    expect(yAxis.querySelectorAll('span').length).toBeGreaterThanOrEqual(2);

    // Hovering with all series hidden shows "No visible series" in tooltip cleanly
    const plot = screen.getByTestId('compact-chart-plot');
    mockPlotRect(plot, { left: 0, width: 400, right: 400 });
    fireEvent.mouseMove(plot, { clientX: 200, clientY: 80 });
    expect(
      within(screen.getByTestId('compact-chart-tooltip')).getByText(
        'No visible series',
      ),
    ).toBeTruthy();
  });
});

describe('SkuFilterBar', () => {
  it('renders Total toggle, presets, dynamic SKU pills with aria-pressed and live counts, and fires handlers', () => {
    const onToggleTotal = vi.fn();
    const onToggleItem = vi.fn();
    const onSelectAll = vi.fn();
    const onSelectNonZero = vi.fn();
    const onSelectTop5 = vi.fn();
    const onClearItems = vi.fn();

    render(
      <SkuFilterBar
        testId="sku-filter"
        itemKeys={['SKU-1001', 'SKU-HT-101', 'SKU-CUSTOM']}
        selectedKeys={new Set(['SKU-1001', 'SKU-CUSTOM'])}
        showTotal={true}
        currentByItem={{
          'SKU-1001': 14,
          'SKU-HT-101': 0,
          'SKU-CUSTOM': 5,
        }}
        unitLabel="plt"
        totalValue={19}
        getColorForKey={(_, idx) => getSkuColor(idx)}
        onToggleTotal={onToggleTotal}
        onToggleItem={onToggleItem}
        onSelectAll={onSelectAll}
        onSelectNonZero={onSelectNonZero}
        onSelectTop5={onSelectTop5}
        onClearItems={onClearItems}
      />,
    );

    expect(screen.getByTestId('sku-filter-summary').textContent).toBe(
      '2 / 3 SKUs shown',
    );

    const totalBtn = screen.getByTestId('sku-filter-total-toggle');
    expect(totalBtn.getAttribute('aria-pressed')).toBe('true');
    expect(totalBtn.textContent).toContain('Total: 19 plt');

    const sku1 = screen.getByTestId('sku-filter-sku-SKU-1001');
    const sku2 = screen.getByTestId('sku-filter-sku-SKU-HT-101');
    const sku3 = screen.getByTestId('sku-filter-sku-SKU-CUSTOM');
    expect(sku1.getAttribute('aria-pressed')).toBe('true');
    expect(sku1.textContent).toContain('14');
    expect(sku2.getAttribute('aria-pressed')).toBe('false');
    expect(sku2.textContent).toContain('0');
    expect(sku3.getAttribute('aria-pressed')).toBe('true');
    expect(sku3.textContent).toContain('5');

    fireEvent.click(totalBtn);
    expect(onToggleTotal).toHaveBeenCalledTimes(1);

    fireEvent.click(sku2);
    expect(onToggleItem).toHaveBeenCalledWith('SKU-HT-101');

    fireEvent.click(screen.getByTestId('sku-filter-preset-all'));
    expect(onSelectAll).toHaveBeenCalledTimes(1);

    fireEvent.click(screen.getByTestId('sku-filter-preset-nonzero'));
    expect(onSelectNonZero).toHaveBeenCalledTimes(1);

    fireEvent.click(screen.getByTestId('sku-filter-preset-top5'));
    expect(onSelectTop5).toHaveBeenCalledTimes(1);

    fireEvent.click(screen.getByTestId('sku-filter-preset-clear'));
    expect(onClearItems).toHaveBeenCalledTimes(1);
  });

  it('renders 18+ dynamic SKUs cleanly inside scrollable wrap container without crashing', () => {
    const keys = Array.from(
      { length: 18 },
      (_, idx) => `SKU-HT-${101 + idx}`,
    );
    const selected = new Set(keys);
    const counts: Record<string, number> = {};
    keys.forEach((k, idx) => {
      counts[k] = (idx + 1) * 3;
    });

    render(
      <SkuFilterBar
        testId="ht-filter"
        itemKeys={keys}
        selectedKeys={selected}
        showTotal={false}
        currentByItem={counts}
        unitLabel="cs"
        totalValue={513}
        getColorForKey={(_, idx) => getSkuColor(idx)}
        onToggleTotal={vi.fn()}
        onToggleItem={vi.fn()}
        onSelectAll={vi.fn()}
        onSelectNonZero={vi.fn()}
        onSelectTop5={vi.fn()}
        onClearItems={vi.fn()}
      />,
    );

    expect(screen.getByTestId('ht-filter-summary').textContent).toBe(
      '18 / 18 SKUs shown',
    );
    expect(
      screen.getByTestId('ht-filter-total-toggle').getAttribute('aria-pressed'),
    ).toBe('false');
    expect(screen.getByTestId('ht-filter-pills').className).toContain(
      'overflow-y-auto',
    );
    for (const key of keys) {
      expect(screen.getByTestId(`ht-filter-sku-${key}`)).toBeTruthy();
    }
  });

  it('renders subtle empty hint when itemKeys is empty', () => {
    render(
      <SkuFilterBar
        testId="empty-filter"
        itemKeys={[]}
        selectedKeys={new Set()}
        showTotal={true}
        currentByItem={{}}
        unitLabel="cs"
        totalValue={0}
        getColorForKey={(_, idx) => getSkuColor(idx)}
        onToggleTotal={vi.fn()}
        onToggleItem={vi.fn()}
        onSelectAll={vi.fn()}
        onSelectNonZero={vi.fn()}
        onSelectTop5={vi.fn()}
        onClearItems={vi.fn()}
      />,
    );

    expect(screen.getByTestId('empty-filter-summary').textContent).toBe(
      '0 / 0 SKUs shown',
    );
    expect(screen.getByTestId('empty-filter-empty').textContent).toContain(
      'No per-item SKU records yet',
    );
  });
});
