import { describe, it, expect, beforeEach, vi } from 'vitest';
import { render, screen, fireEvent, waitFor, act } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { OrderTimelinePage } from '../OrderTimelinePage';
import { OrderTimelineChart } from '../../components/orders/OrderTimelineChart';
import { useSimStore, type SimStore } from '../../store/useSimStore';
import type {
  OrderTimelineItem,
  OrderTimelineResponse,
  WarehouseSnapshotPayload,
} from '../../types/warehouse';

function makeSnapshot(
  overrides: Partial<WarehouseSnapshotPayload> = {},
): WarehouseSnapshotPayload {
  return {
    profile_id: 'default_warehouse',
    profile_name: 'default_warehouse',
    state_id: 'state-1',
    state_name: 'State 1',
    mode: 'LIVE',
    run_status: 'PAUSED',
    sim_time: 180,
    sim_time_formatted: '00:03:00',
    speed_multiplier: 1,
    high_speed_aggregation_active: false,
    high_bay_zone: {
      zone_id: 'ZONE_1_HIGH_BAY',
      total_pallets: 100,
      full_pallets_count: 80,
      partial_pallets_count: 20,
      total_cases: 4000,
      sku_breakdown: [],
      sample_lus: [],
    },
    repacking_stations: [],
    scp_reserve_zone: {
      zone_id: 'ZONE_3_SCP_RESERVE',
      current_trays: 100,
      inbound_reserved_trays: 5,
      max_trays: 200,
      utilization_pct: 50,
      hours_of_supply: 2.5,
      target_hours_of_supply: 2.0,
      health_level: 'EMERALD',
      sku_tray_counts: {},
      sample_trays: [],
    },
    picking_stations: [],
    shipping_buffer_zone: {
      zone_id: 'ZONE_5_SHIPPING_BUFFER',
      completed_pallets_count: 1,
      total_cases_shipped: 30,
      on_time_pct: 100,
      outbound_pallets: [],
    },
    corridors: {
      CORRIDOR_A_FORWARD: {
        corridor_id: 'CORRIDOR_A_FORWARD',
        source_zone: 'ZONE_1_HIGH_BAY',
        target_zone: 'ZONE_2_REPACKING',
        direction: 'FORWARD',
        loading_aid_type: 'PALLET',
        active_transit_count: 0,
        flow_rate_lus_per_min: 0,
        high_speed_aggregated_mode: false,
        in_transit_lus: [],
      },
      CORRIDOR_A_RETURN: {
        corridor_id: 'CORRIDOR_A_RETURN',
        source_zone: 'ZONE_2_REPACKING',
        target_zone: 'ZONE_1_HIGH_BAY',
        direction: 'RETURN',
        loading_aid_type: 'PALLET',
        active_transit_count: 0,
        flow_rate_lus_per_min: 0,
        high_speed_aggregated_mode: false,
        in_transit_lus: [],
      },
      CORRIDOR_B: {
        corridor_id: 'CORRIDOR_B',
        source_zone: 'ZONE_2_REPACKING',
        target_zone: 'ZONE_3_SCP_RESERVE',
        direction: 'UNIDIRECTIONAL',
        loading_aid_type: 'TRAY',
        active_transit_count: 0,
        flow_rate_lus_per_min: 0,
        high_speed_aggregated_mode: false,
        in_transit_lus: [],
      },
      CORRIDOR_C: {
        corridor_id: 'CORRIDOR_C',
        source_zone: 'ZONE_3_SCP_RESERVE',
        target_zone: 'ZONE_4_PICKING',
        direction: 'UNIDIRECTIONAL',
        loading_aid_type: 'TRAY',
        active_transit_count: 0,
        flow_rate_lus_per_min: 0,
        high_speed_aggregated_mode: false,
        in_transit_lus: [],
      },
      CORRIDOR_D: {
        corridor_id: 'CORRIDOR_D',
        source_zone: 'ZONE_4_PICKING',
        target_zone: 'ZONE_5_SHIPPING_BUFFER',
        direction: 'UNIDIRECTIONAL',
        loading_aid_type: 'PALLET',
        active_transit_count: 0,
        flow_rate_lus_per_min: 0,
        high_speed_aggregated_mode: false,
        in_transit_lus: [],
      },
    },
    ...overrides,
  };
}

function makeOrder(
  overrides: Partial<OrderTimelineItem> = {},
): OrderTimelineItem {
  return {
    pio_id: 'pio-1',
    pio_number: 'PIO-001',
    status: 'COMPLETED',
    lifecycle_stage: 'SHIPPED',
    total_cases_required: 30,
    total_cases_picked: 30,
    sku_count: 4,
    target_station_code: 'PS-01',
    created_sim_time: 0,
    planned_start_time: 20,
    planned_finish_time: 140,
    latest_finish_time: 200,
    actual_start_time: 20,
    actual_finish_time: 130,
    repacking_start_time: 20,
    repacking_end_time: 70,
    picking_start_time: 70,
    picking_end_time: 130,
    shipped_sim_time: 150,
    is_on_time: true,
    linked_rpo_count: 2,
    stages: [
      {
        stage: 'PLANNED',
        status: 'COMPLETED',
        start_sim_time: 0,
        end_sim_time: 20,
        duration_s: 20,
      },
      {
        stage: 'REPACKING',
        status: 'COMPLETED',
        start_sim_time: 20,
        end_sim_time: 70,
        duration_s: 50,
      },
      {
        stage: 'PICKING',
        status: 'COMPLETED',
        start_sim_time: 70,
        end_sim_time: 130,
        duration_s: 60,
      },
      {
        stage: 'SHIPPING',
        status: 'COMPLETED',
        start_sim_time: 130,
        end_sim_time: 150,
        duration_s: 20,
      },
      {
        stage: 'SHIPPED',
        status: 'COMPLETED',
        start_sim_time: 150,
        end_sim_time: 150,
        duration_s: 0,
      },
    ],
    ...overrides,
  };
}

function makeOrderTimelineResponse(
  orders: OrderTimelineItem[],
  overrides: Partial<OrderTimelineResponse> = {},
): OrderTimelineResponse {
  return {
    profile_id: 'default_warehouse',
    state_id: 'state-1',
    current_sim_time: 180,
    total_orders: orders.length,
    filtered_orders_count: orders.length,
    counts_by_stage: {
      PLANNED: orders.filter((o) => o.lifecycle_stage === 'PLANNED').length,
      REPACKING: orders.filter((o) => o.lifecycle_stage === 'REPACKING').length,
      PICKING: orders.filter((o) => o.lifecycle_stage === 'PICKING').length,
      SHIPPING: orders.filter((o) => o.lifecycle_stage === 'SHIPPING').length,
      SHIPPED: orders.filter((o) => o.lifecycle_stage === 'SHIPPED').length,
      BLOCKED: orders.filter((o) => o.lifecycle_stage === 'BLOCKED').length,
    },
    orders,
    ...overrides,
  };
}

function renderOrderTimelinePage() {
  return render(
    <MemoryRouter>
      <OrderTimelinePage />
    </MemoryRouter>,
  );
}

describe('OrderTimelinePage & OrderTimelineChart', () => {
  let fetchOrderTimelineSpy: ReturnType<
    typeof vi.fn<Parameters<SimStore['fetchOrderTimeline']>, Promise<void>>
  >;
  let selectEntitySpy: ReturnType<
    typeof vi.fn<Parameters<SimStore['selectEntity']>, Promise<void>>
  >;

  const shippedMultiStageOrder = makeOrder();
  const directReservePickingOrder = makeOrder({
    pio_id: 'pio-2',
    pio_number: 'PIO-002',
    status: 'IN_PROGRESS',
    lifecycle_stage: 'PICKING',
    total_cases_required: 20,
    total_cases_picked: 8,
    sku_count: 2,
    target_station_code: 'PS-02',
    created_sim_time: 30,
    planned_start_time: 40,
    planned_finish_time: 160,
    latest_finish_time: 220,
    actual_start_time: 40,
    actual_finish_time: null,
    repacking_start_time: null,
    repacking_end_time: null,
    picking_start_time: 40,
    picking_end_time: null,
    shipped_sim_time: null,
    is_on_time: true,
    linked_rpo_count: 0,
    stages: [
      {
        stage: 'PLANNED',
        status: 'COMPLETED',
        start_sim_time: 30,
        end_sim_time: 40,
        duration_s: 10,
      },
      {
        stage: 'PICKING',
        status: 'ACTIVE',
        start_sim_time: 40,
        end_sim_time: null,
        duration_s: 140,
      },
      {
        stage: 'SHIPPED',
        status: 'PENDING',
        start_sim_time: null,
        end_sim_time: null,
        duration_s: null,
      },
    ],
  });

  const blockedOrder = makeOrder({
    pio_id: 'pio-3',
    pio_number: 'PIO-003',
    status: 'BLOCKED',
    lifecycle_stage: 'BLOCKED',
    total_cases_required: 15,
    total_cases_picked: 0,
    sku_count: 1,
    target_station_code: null,
    created_sim_time: 10,
    planned_start_time: 25,
    planned_finish_time: 100,
    latest_finish_time: 120,
    actual_start_time: null,
    actual_finish_time: null,
    repacking_start_time: null,
    repacking_end_time: null,
    picking_start_time: null,
    picking_end_time: null,
    shipped_sim_time: null,
    is_on_time: false,
    linked_rpo_count: 1,
    stages: [
      {
        stage: 'PLANNED',
        status: 'COMPLETED',
        start_sim_time: 10,
        end_sim_time: 25,
        duration_s: 15,
      },
      {
        stage: 'BLOCKED',
        status: 'BLOCKED',
        start_sim_time: 25,
        end_sim_time: null,
        duration_s: null,
      },
    ],
  });

  beforeEach(() => {
    fetchOrderTimelineSpy = vi
      .fn<Parameters<SimStore['fetchOrderTimeline']>, Promise<void>>()
      .mockResolvedValue(undefined);
    selectEntitySpy = vi
      .fn<Parameters<SimStore['selectEntity']>, Promise<void>>()
      .mockResolvedValue(undefined);

    useSimStore.setState({
      activeProfileId: 'default_warehouse',
      activeStateId: 'state-1',
      mode: 'LIVE',
      replaySimTime: null,
      dataRevision: 0,
      selectedEntityId: null,
      selectedEntityType: null,
      snapshot: makeSnapshot(),
      orderTimeline: makeOrderTimelineResponse([
        shippedMultiStageOrder,
        directReservePickingOrder,
        blockedOrder,
      ]),
      isLoadingOrderTimeline: false,
      fetchOrderTimeline: fetchOrderTimelineSpy,
      selectEntity: selectEntitySpy,
    });
  });

  it('renders multi-stage PIOs with stage bars, SLA markers, essential info, and continuous playhead', () => {
    renderOrderTimelinePage();

    expect(screen.getByTestId('order-timeline-page')).toBeInTheDocument();
    expect(screen.getByTestId('timeline-playhead')).toBeInTheDocument();

    const row1 = screen.getByTestId('order-timeline-row-PIO-001');
    expect(row1).toHaveTextContent('PIO-001');
    expect(row1).toHaveTextContent('30/30 cases · 4 SKUs');
    expect(row1).toHaveTextContent('PS-01');
    expect(row1).toHaveTextContent('On Time');

    expect(
      screen.getByTestId('order-stage-bar-PIO-001-PLANNED'),
    ).toBeInTheDocument();
    expect(
      screen.getByTestId('order-stage-bar-PIO-001-REPACKING'),
    ).toBeInTheDocument();
    expect(
      screen.getByTestId('order-stage-bar-PIO-001-PICKING'),
    ).toBeInTheDocument();
    expect(
      screen.getByTestId('order-stage-bar-PIO-001-SHIPPING'),
    ).toBeInTheDocument();
    expect(
      screen.getByTestId('order-stage-bar-PIO-001-SHIPPED'),
    ).toBeInTheDocument();
    expect(
      screen.getByTestId('order-sla-marker-PIO-001'),
    ).toBeInTheDocument();
  });

  it('renders direct-from-reserve PIOs (omitting REPACKING and PENDING) and BLOCKED PIOs with null end_sim_time', () => {
    renderOrderTimelinePage();

    const row2 = screen.getByTestId('order-timeline-row-PIO-002');
    expect(row2).toHaveTextContent('8/20 cases · 2 SKUs');
    expect(
      screen.getByTestId('order-stage-bar-PIO-002-PLANNED'),
    ).toBeInTheDocument();
    expect(
      screen.queryByTestId('order-stage-bar-PIO-002-REPACKING'),
    ).not.toBeInTheDocument();
    expect(
      screen.getByTestId('order-stage-bar-PIO-002-PICKING'),
    ).toBeInTheDocument();
    expect(
      screen.queryByTestId('order-stage-bar-PIO-002-SHIPPED'),
    ).not.toBeInTheDocument();

    const row3 = screen.getByTestId('order-timeline-row-PIO-003');
    expect(row3).toHaveTextContent('Unassigned');
    expect(row3).toHaveTextContent('Blocked');
    const blockedBar = screen.getByTestId('order-stage-bar-PIO-003-BLOCKED');
    expect(blockedBar).toBeInTheDocument();
    expect(blockedBar.style.left).not.toContain('NaN');
    expect(blockedBar.style.width).not.toContain('NaN');
  });

  it('renders zero-duration stages at t=0 with positive minWidth (>= 4px) and handles empty orders without NaN styles', () => {
    const zeroDurationOrder = makeOrder({
      pio_id: 'pio-zero',
      pio_number: 'PIO-000',
      status: 'PLANNED',
      lifecycle_stage: 'PLANNED',
      created_sim_time: 0,
      planned_start_time: 0,
      planned_finish_time: 0,
      latest_finish_time: 0,
      actual_start_time: null,
      actual_finish_time: null,
      repacking_start_time: null,
      repacking_end_time: null,
      picking_start_time: null,
      picking_end_time: null,
      shipped_sim_time: null,
      is_on_time: true,
      linked_rpo_count: 0,
      stages: [
        {
          stage: 'PLANNED',
          status: 'ACTIVE',
          start_sim_time: 0,
          end_sim_time: 0,
          duration_s: 0,
        },
      ],
    });

    const { rerender } = render(
      <OrderTimelineChart
        orders={[zeroDurationOrder]}
        currentSimTime={0}
        zoom={1}
        onSelectOrder={vi.fn()}
      />,
    );

    const zeroBar = screen.getByTestId('order-stage-bar-PIO-000-PLANNED');
    expect(parseFloat(zeroBar.style.minWidth)).toBeGreaterThanOrEqual(4);
    expect(zeroBar.style.left).toBe('0%');
    expect(zeroBar.style.width).toBe('0%');
    expect(zeroBar.style.left).not.toContain('NaN');
    expect(zeroBar.style.width).not.toContain('NaN');

    const playhead = screen.getByTestId('timeline-playhead');
    expect(playhead.style.left).toBe('0%');
    expect(playhead.style.left).not.toContain('NaN');

    rerender(
      <OrderTimelineChart
        orders={[]}
        currentSimTime={0}
        zoom={1}
        onSelectOrder={vi.fn()}
      />,
    );

    expect(
      screen.getByText('No orders match the current filters'),
    ).toBeInTheDocument();
    const emptyPlayhead = screen.getByTestId('timeline-playhead');
    expect(emptyPlayhead.style.left).toBe('0%');
    expect(emptyPlayhead.style.left).not.toContain('NaN');
  });

  it('supports stage chips, status filter, search by PIO#/station, and zoom controls (1x -> 2x -> 4x)', async () => {
    renderOrderTimelinePage();

    await waitFor(() => {
      expect(fetchOrderTimelineSpy).toHaveBeenCalledTimes(1);
    });
    expect(fetchOrderTimelineSpy).toHaveBeenLastCalledWith();

    // Stage chips: PICKING -> SHIPPING -> BLOCKED -> ALL
    fireEvent.click(screen.getByTestId('order-stage-chip-PICKING'));
    await waitFor(() => {
      expect(fetchOrderTimelineSpy).toHaveBeenCalledWith({
        stage: 'PICKING',
        limit: 500,
      });
    });
    expect(
      screen.getByTestId('order-timeline-row-PIO-002'),
    ).toBeInTheDocument();
    expect(
      screen.queryByTestId('order-timeline-row-PIO-001'),
    ).not.toBeInTheDocument();

    fireEvent.click(screen.getByTestId('order-stage-chip-SHIPPING'));
    await waitFor(() => {
      expect(fetchOrderTimelineSpy).toHaveBeenCalledWith({
        stage: 'SHIPPING',
        limit: 500,
      });
    });
    expect(
      screen.getByText('No orders match the current filters'),
    ).toBeInTheDocument();

    fireEvent.click(screen.getByTestId('order-stage-chip-BLOCKED'));
    await waitFor(() => {
      expect(fetchOrderTimelineSpy).toHaveBeenCalledWith({
        stage: 'BLOCKED',
        limit: 500,
      });
    });
    expect(
      screen.getByTestId('order-timeline-row-PIO-003'),
    ).toBeInTheDocument();

    fireEvent.click(screen.getByTestId('order-stage-chip-ALL'));
    await waitFor(() => {
      expect(fetchOrderTimelineSpy).toHaveBeenLastCalledWith();
    });

    // Status filter
    const statusSelect = screen.getByLabelText('Filter by order status');
    fireEvent.change(statusSelect, { target: { value: 'COMPLETED' } });
    await waitFor(() => {
      expect(fetchOrderTimelineSpy).toHaveBeenCalledWith({
        status: 'COMPLETED',
        limit: 500,
      });
    });
    expect(
      screen.getByTestId('order-timeline-row-PIO-001'),
    ).toBeInTheDocument();
    expect(
      screen.queryByTestId('order-timeline-row-PIO-002'),
    ).not.toBeInTheDocument();

    fireEvent.change(statusSelect, { target: { value: 'ALL' } });
    await waitFor(() => {
      expect(fetchOrderTimelineSpy).toHaveBeenLastCalledWith();
    });

    // Search by PIO number and target_station_code
    const searchInput = screen.getByLabelText('Search orders');
    fireEvent.change(searchInput, { target: { value: 'PS-02' } });
    expect(
      screen.getByTestId('order-timeline-row-PIO-002'),
    ).toBeInTheDocument();
    expect(
      screen.queryByTestId('order-timeline-row-PIO-001'),
    ).not.toBeInTheDocument();

    fireEvent.change(searchInput, { target: { value: 'PIO-003' } });
    expect(
      screen.getByTestId('order-timeline-row-PIO-003'),
    ).toBeInTheDocument();
    expect(
      screen.queryByTestId('order-timeline-row-PIO-002'),
    ).not.toBeInTheDocument();

    fireEvent.change(searchInput, { target: { value: '' } });

    // Zoom controls (1x -> 2x -> 4x)
    const canvas = screen.getByTestId('order-timeline-canvas');
    expect(canvas.style.width).toBe('100%');

    fireEvent.click(screen.getByRole('button', { name: '2x' }));
    expect(canvas.style.width).toBe('200%');

    fireEvent.click(screen.getByRole('button', { name: '4x' }));
    expect(canvas.style.width).toBe('400%');

    fireEvent.click(screen.getByRole('button', { name: '1x' }));
    expect(canvas.style.width).toBe('100%');
  });

  it('invokes selectEntity(pio_id, "PIO") when clicking a PIO row or any stage bar', () => {
    renderOrderTimelinePage();

    fireEvent.click(screen.getByTestId('order-timeline-row-PIO-001'));
    expect(selectEntitySpy).toHaveBeenCalledTimes(1);
    expect(selectEntitySpy).toHaveBeenCalledWith('pio-1', 'PIO');

    fireEvent.click(screen.getByTestId('order-stage-bar-PIO-002-PICKING'));
    expect(selectEntitySpy).toHaveBeenCalledTimes(2);
    expect(selectEntitySpy).toHaveBeenLastCalledWith('pio-2', 'PIO');
  });

  it('renders pagination footer when filtered_orders_count > orders.length and requests limit 1000 on Load More', async () => {
    useSimStore.setState({
      orderTimeline: makeOrderTimelineResponse(
        [shippedMultiStageOrder, directReservePickingOrder],
        {
          total_orders: 800,
          filtered_orders_count: 800,
        },
      ),
    });

    renderOrderTimelinePage();

    expect(screen.getByTestId('order-timeline-pagination')).toHaveTextContent(
      'Showing 2 of 800 orders',
    );
    const loadMoreBtn = screen.getByRole('button', {
      name: 'Load More (+500)',
    });
    fireEvent.click(loadMoreBtn);

    await waitFor(() => {
      expect(fetchOrderTimelineSpy).toHaveBeenCalledWith({ limit: 1000 });
    });
  });

  it('refreshes on activeStateId switch or dataRevision increment while PAUSED and keeps rows visible during background loading', async () => {
    renderOrderTimelinePage();

    await waitFor(() => {
      expect(fetchOrderTimelineSpy).toHaveBeenCalledTimes(1);
    });

    // Switch saved state
    act(() => {
      useSimStore.setState({ activeStateId: 'state-2' });
    });

    await waitFor(() => {
      expect(fetchOrderTimelineSpy).toHaveBeenCalledTimes(2);
    });

    // Increment dataRevision while PAUSED (e.g., rewind or generateOrders)
    act(() => {
      useSimStore.setState({ dataRevision: 1 });
    });

    await waitFor(() => {
      expect(fetchOrderTimelineSpy).toHaveBeenCalledTimes(3);
    });

    // Background refresh keeps existing timeline rows visible without flashing skeleton
    act(() => {
      useSimStore.setState({ isLoadingOrderTimeline: true });
    });

    expect(
      screen.getByTestId('order-timeline-refreshing'),
    ).toBeInTheDocument();
    expect(
      screen.queryByTestId('order-timeline-skeleton'),
    ).not.toBeInTheDocument();
    expect(
      screen.getByTestId('order-timeline-row-PIO-001'),
    ).toBeInTheDocument();
  });

  it('shows replay notice and replay cursor when mode is REPLAY', () => {
    useSimStore.setState({
      mode: 'REPLAY',
      replaySimTime: 95,
      snapshot: makeSnapshot({ mode: 'REPLAY' }),
    });

    renderOrderTimelinePage();

    expect(
      screen.getByTestId('order-timeline-replay-notice'),
    ).toBeInTheDocument();
    expect(screen.getByTestId('timeline-replay-cursor')).toBeInTheDocument();
  });

  it('places PLANNED, REPACKING, PICKING, SHIPPING, and SHIPPED on 5 distinct vertical sub-lanes with strictly increasing topPx', () => {
    const overlappingStagesOrder = makeOrder({
      pio_id: 'pio-overlap',
      pio_number: 'PIO-OVERLAP',
      stages: [
        {
          stage: 'PLANNED',
          status: 'COMPLETED',
          start_sim_time: 0,
          end_sim_time: 30,
          duration_s: 30,
        },
        {
          stage: 'REPACKING',
          status: 'COMPLETED',
          start_sim_time: 10,
          end_sim_time: 80,
          duration_s: 70,
        },
        {
          stage: 'PICKING',
          status: 'COMPLETED',
          start_sim_time: 40,
          end_sim_time: 140,
          duration_s: 100,
        },
        {
          stage: 'SHIPPING',
          status: 'COMPLETED',
          start_sim_time: 110,
          end_sim_time: 160,
          duration_s: 50,
        },
        {
          stage: 'SHIPPED',
          status: 'COMPLETED',
          start_sim_time: 160,
          end_sim_time: 160,
          duration_s: 0,
        },
      ],
    });

    render(
      <OrderTimelineChart
        orders={[shippedMultiStageOrder, overlappingStagesOrder]}
        currentSimTime={180}
        zoom={1}
        onSelectOrder={vi.fn()}
      />,
    );

    const canonicalStages = [
      'PLANNED',
      'REPACKING',
      'PICKING',
      'SHIPPING',
      'SHIPPED',
    ] as const;

    for (const pioNum of ['PIO-001', 'PIO-OVERLAP']) {
      const tops = canonicalStages.map((stage, idx) => {
        const bar = screen.getByTestId(`order-stage-bar-${pioNum}-${stage}`);
        expect(bar).toHaveAttribute('data-lane-index', String(idx));
        expect(bar).toHaveAttribute('data-stage-type', stage);
        return parseFloat(bar.style.top);
      });

      for (let i = 1; i < tops.length; i++) {
        expect(tops[i]).toBeGreaterThan(tops[i - 1]);
      }
    }
  });

  it('renders multiple stage instances on separate sub-lanes with unique keys/testids, compact labels, aligned SLA/playhead, and click selection', () => {
    const onSelectOrder = vi.fn();
    const consoleErrorSpy = vi
      .spyOn(console, 'error')
      .mockImplementation(() => {});

    try {
      const multiInstanceOrder = makeOrder({
        pio_id: 'pio-multi',
        pio_number: 'PIO-MULTI',
        status: 'IN_PROGRESS',
        lifecycle_stage: 'SHIPPING',
        latest_finish_time: 210,
        stages: [
          {
            stage: 'REPACKING',
            status: 'COMPLETED',
            start_sim_time: 20,
            end_sim_time: 80,
            duration_s: 60,
            instance_id: 'RPO-000001',
            label: 'RPO-000001 · RS-01',
            entity_id: 'rpo-1',
            entity_code: 'RPO-000001',
          },
          {
            stage: 'REPACKING',
            status: 'COMPLETED',
            start_sim_time: 25,
            end_sim_time: 95,
            duration_s: 70,
            instance_id: 'RPO-000002',
            label: 'RPO-000002 · RS-02',
            entity_id: 'rpo-2',
            entity_code: 'RPO-000002',
          },
          {
            stage: 'PICKING',
            status: 'COMPLETED',
            start_sim_time: 70,
            end_sim_time: 140,
            duration_s: 70,
            instance_id: 'PIO-MULTI',
            label: 'PS-01',
            entity_id: 'pio-multi',
            entity_code: 'PIO-MULTI',
          },
          {
            stage: 'SHIPPING',
            status: 'COMPLETED',
            start_sim_time: 140,
            end_sim_time: 165,
            duration_s: 25,
            instance_id: 'TPO-000010',
            label: 'TPO-000010',
            entity_id: 'tpo-10',
            entity_code: 'TPO-000010',
          },
          {
            stage: 'SHIPPING',
            status: 'ACTIVE',
            start_sim_time: 165,
            end_sim_time: 170,
            duration_s: 5,
            instance_id: 'TPO-000011',
            label: 'TPO-000011',
            entity_id: 'tpo-11',
            entity_code: 'TPO-000011',
          },
        ],
      });

      render(
        <OrderTimelineChart
          orders={[multiInstanceOrder]}
          currentSimTime={180}
          zoom={1}
          onSelectOrder={onSelectOrder}
        />,
      );

      expect(consoleErrorSpy).not.toHaveBeenCalled();

      expect(screen.getByTestId('order-lane-count-PIO-MULTI')).toHaveTextContent(
        '5 lanes',
      );
      expect(
        screen.getByTestId('order-sla-marker-PIO-MULTI'),
      ).toBeInTheDocument();
      expect(screen.getByTestId('timeline-playhead')).toBeInTheDocument();

      const expectedInstances = [
        {
          testId: 'order-stage-bar-PIO-MULTI-REPACKING-RPO-000001',
          label: 'RPO-000001 · RS-01',
          laneIndex: '0',
        },
        {
          testId: 'order-stage-bar-PIO-MULTI-REPACKING-RPO-000002',
          label: 'RPO-000002 · RS-02',
          laneIndex: '1',
        },
        {
          testId: 'order-stage-bar-PIO-MULTI-PICKING',
          label: 'PS-01',
          laneIndex: '2',
        },
        {
          testId: 'order-stage-bar-PIO-MULTI-SHIPPING-TPO-000010',
          label: 'TPO-000010',
          laneIndex: '3',
        },
        {
          testId: 'order-stage-bar-PIO-MULTI-SHIPPING-TPO-000011',
          label: 'TPO-000011',
          laneIndex: '4',
        },
      ];

      const bars = expectedInstances.map((spec) => {
        const bar = screen.getByTestId(spec.testId);
        expect(bar).toHaveAttribute('data-lane-index', spec.laneIndex);
        expect(bar).toHaveTextContent(spec.label);
        return bar;
      });

      for (let i = 1; i < bars.length; i++) {
        const prevBottom =
          parseFloat(bars[i - 1].style.top) +
          parseFloat(bars[i - 1].style.height);
        const currTop = parseFloat(bars[i].style.top);
        expect(currTop).toBeGreaterThan(prevBottom);
      }

      bars.forEach((bar) => {
        fireEvent.click(bar);
      });
      expect(onSelectOrder).toHaveBeenCalledTimes(bars.length);
      for (const call of onSelectOrder.mock.calls) {
        expect(call[0]).toBe('pio-multi');
      }
    } finally {
      consoleErrorSpy.mockRestore();
    }
  });
});
