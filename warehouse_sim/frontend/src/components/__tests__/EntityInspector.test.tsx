import { describe, it, expect, beforeEach, vi } from 'vitest';
import { render, screen, fireEvent, within, act } from '@testing-library/react';
import { EntityInspector } from '../EntityInspector';
import { useSimStore } from '../../store/useSimStore';
import type { EntityInspectorDetail } from '../../types/warehouse';

describe('EntityInspector Component', () => {
  beforeEach(() => {
    useSimStore.setState({
      selectedEntityId: null,
      selectedEntityType: null,
      selectedEntityDetail: null,
      isLoadingEntityDetail: false,
      lastError: null,
    });
  });

  it('test_inspector_renders_empty_when_no_entity_selected', () => {
    const { container } = render(<EntityInspector />);

    expect(container.firstChild).toBeNull();
    expect(screen.queryByTestId('entity-inspector')).not.toBeInTheDocument();
  });

  it('test_inspector_renders_loading_skeleton', () => {
    useSimStore.setState({
      selectedEntityId: 'LU-1001',
      selectedEntityType: 'LU',
      isLoadingEntityDetail: true,
      selectedEntityDetail: null,
      lastError: null,
    });

    render(<EntityInspector />);

    expect(screen.getByTestId('entity-inspector')).toBeInTheDocument();
    expect(screen.getByTestId('inspector-loading')).toBeInTheDocument();
    expect(screen.queryByTestId('section-general-info')).not.toBeInTheDocument();
  });

  it('test_inspector_renders_error_with_retry', () => {
    const selectEntitySpy = vi.fn();
    useSimStore.setState({
      selectedEntityId: 'LU-1001',
      selectedEntityType: 'LU',
      isLoadingEntityDetail: false,
      lastError: 'Simulation service connection timed out',
      selectEntity: selectEntitySpy,
    });

    render(<EntityInspector />);

    expect(screen.getByTestId('inspector-error')).toBeInTheDocument();
    expect(
      screen.getByText(/Simulation service connection timed out/i)
    ).toBeInTheDocument();

    const retryBtn = screen.getByTestId('retry-inspect-button');
    expect(retryBtn).toBeInTheDocument();
    fireEvent.click(retryBtn);

    expect(selectEntitySpy).toHaveBeenCalledWith('LU-1001', 'LU');
  });

  it('test_inspector_renders_lu_detail', () => {
    const mockLuDetail: EntityInspectorDetail = {
      entity_id: 'lu-uuid-1',
      entity_type: 'LU',
      name: 'LU-90001',
      status: 'HIGH_BAY_RESERVE',
      general_info: {
        barcode: 'LU-90001',
        loading_aid_name: 'EUR_PALLET',
        is_homogeneous: true,
        is_robot_compatible: true,
        current_area: 'HIGH_BAY_RESERVE',
        sim_time: 125.4,
      },
      packaging_version: {
        pkv_code: 'PKV-100',
        description: 'Industrial Heavy Cans',
        cases_per_layer: 8,
        layers_per_pallet: 4,
        total_cases: 32,
        case_weight_kg: 10.5,
        case_length_m: 0.4,
        case_width_m: 0.3,
        case_height_m: 0.25,
        case_volume_m3: 0.03,
      },
      cubature: {
        cubature_code: 'STD_PALLET_CUBATURE',
        max_load_volume_m3: 1.5,
        current_load_volume_m3: 0.96,
        max_weight_kg: 1000.0,
      },
      items: [
        {
          item_number: 'SKU-A101',
          pkv_code: 'PKV-100',
          case_quantity: 32,
          layer_quantity: 4,
        },
      ],
      raw_data: {
        id: 'lu-uuid-1',
        barcode: 'LU-90001',
      },
    };

    useSimStore.setState({
      selectedEntityId: 'lu-uuid-1',
      selectedEntityType: 'LU',
      selectedEntityDetail: mockLuDetail,
      isLoadingEntityDetail: false,
      lastError: null,
    });

    render(<EntityInspector />);

    // Header assertions
    expect(screen.getByTestId('entity-title')).toHaveTextContent('LU-90001');
    expect(screen.getByTestId('entity-type-badge')).toHaveTextContent('LU');
    expect(screen.getByTestId('entity-status-badge')).toHaveTextContent(
      'HIGH_BAY_RESERVE'
    );

    // General info assertions
    expect(screen.getByTestId('homogeneous-pill')).toHaveTextContent('Homogeneous');
    expect(screen.getByTestId('robot-compatible-pill')).toHaveTextContent(
      'Robot Compatible'
    );
    expect(screen.getByText(/Sim: 125.4s/i)).toBeInTheDocument();

    // Packaging specs assertions
    expect(screen.getByTestId('section-packaging-spec')).toBeInTheDocument();
    expect(screen.getAllByText('PKV-100').length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText('Industrial Heavy Cans')).toBeInTheDocument();
    expect(screen.getByText(/0.40 × 0.30 × 0.25 m/i)).toBeInTheDocument();
    expect(screen.getByText(/10.50 kg/i)).toBeInTheDocument();

    // Cubature utilization assertions (0.96 / 1.5 = 64%)
    expect(screen.getByTestId('section-cubature')).toBeInTheDocument();
    expect(screen.getByText(/64%/i)).toBeInTheDocument();
    const progressBar = screen.getByRole('progressbar');
    expect(progressBar).toHaveAttribute('aria-valuenow', '64');

    // Items table assertions
    expect(screen.getByTestId('section-items')).toBeInTheDocument();
    expect(screen.getByText('SKU-A101')).toBeInTheDocument();
    expect(screen.getAllByText('32').length).toBeGreaterThanOrEqual(1);

    // Raw data details
    expect(screen.getByTestId('details-raw-data')).toBeInTheDocument();
  });

  it('test_inspector_renders_station_detail', () => {
    const mockStationDetail: EntityInspectorDetail = {
      entity_id: 'sta-uuid-1',
      entity_type: 'STATION',
      name: 'WS-REPACK-01',
      status: 'BUSY',
      general_info: {
        station_code: 'WS-REPACK-01',
        operator_type: 'ROBOT',
        current_area: 'ZONE_2_REPACKING',
      },
      order_lineage: {
        active_order_id: 'rpo-uuid-42',
        active_order_number: 'RPO-7788',
        active_order_type: 'RPO',
        current_lu_barcode: 'LU-5544',
        planned_start_time: 100.0,
        planned_finish_time: 250.0,
      },
      raw_data: {
        id: 'sta-uuid-1',
        station_code: 'WS-REPACK-01',
      },
    };

    useSimStore.setState({
      selectedEntityId: 'sta-uuid-1',
      selectedEntityType: 'STATION',
      selectedEntityDetail: mockStationDetail,
      isLoadingEntityDetail: false,
      lastError: null,
    });

    render(<EntityInspector />);

    expect(screen.getByTestId('entity-title')).toHaveTextContent('WS-REPACK-01');
    expect(screen.getByTestId('entity-type-badge')).toHaveTextContent('STATION');
    expect(screen.getByTestId('entity-status-badge')).toHaveTextContent('BUSY');

    // Active order card and link
    expect(screen.getByTestId('section-order-lineage')).toBeInTheDocument();
    expect(screen.getByText('RPO-7788')).toBeInTheDocument();
    expect(screen.getByTestId('btn-inspect-active-order')).toBeInTheDocument();

    // Current LU link
    expect(screen.getByTestId('btn-inspect-current-lu')).toHaveTextContent(
      'LU-5544'
    );

    // Timestamps
    expect(screen.getByText(/100.0s/i)).toBeInTheDocument();
    expect(screen.getByText(/250.0s/i)).toBeInTheDocument();
  });

  it('test_inspector_drill_down_navigation', () => {
    const selectEntitySpy = vi.fn();
    const mockStationDetail: EntityInspectorDetail = {
      entity_id: 'sta-uuid-1',
      entity_type: 'STATION',
      name: 'WS-REPACK-01',
      status: 'BUSY',
      general_info: {
        station_code: 'WS-REPACK-01',
      },
      order_lineage: {
        active_order_id: 'rpo-uuid-42',
        active_order_number: 'RPO-7788',
        active_order_type: 'RPO',
        current_lu_barcode: 'LU-5544',
      },
    };

    useSimStore.setState({
      selectedEntityId: 'sta-uuid-1',
      selectedEntityType: 'STATION',
      selectedEntityDetail: mockStationDetail,
      isLoadingEntityDetail: false,
      lastError: null,
      selectEntity: selectEntitySpy,
    });

    render(<EntityInspector />);

    // 1. Click active order button
    const inspectOrderBtn = screen.getByTestId('btn-inspect-active-order');
    fireEvent.click(inspectOrderBtn);
    expect(selectEntitySpy).toHaveBeenCalledWith('rpo-uuid-42', 'RPO');

    // 2. Click current LU link
    const inspectLuBtn = screen.getByTestId('btn-inspect-current-lu');
    fireEvent.click(inspectLuBtn);
    expect(selectEntitySpy).toHaveBeenCalledWith('LU-5544', 'LU');
  });

  it('test_inspector_close_action', () => {
    const clearSelectedEntitySpy = vi.fn();

    useSimStore.setState({
      selectedEntityId: 'LU-1001',
      selectedEntityType: 'LU',
      selectedEntityDetail: {
        entity_id: 'LU-1001',
        entity_type: 'LU',
        name: 'LU-1001',
        general_info: {},
      },
      clearSelectedEntity: clearSelectedEntitySpy,
    });

    render(<EntityInspector />);

    const closeBtn = screen.getByRole('button', { name: /Close Inspector/i });
    expect(closeBtn).toBeInTheDocument();

    fireEvent.click(closeBtn);
    expect(clearSelectedEntitySpy).toHaveBeenCalledTimes(1);
  });

  it('test_inspector_renders_tpo_detail', () => {
    const selectEntitySpy = vi.fn();
    const baseTpoDetail: EntityInspectorDetail = {
      entity_id: 'tpo-uuid-101',
      entity_type: 'TPO',
      name: 'TPO-101',
      status: 'IN_PROGRESS',
      general_info: {
        tpo_number: 'TPO-101',
        lu_barcode: 'LU-TRAY-201',
        source_zone: 'ZONE_2_REPACKING',
        target_zone: 'ZONE_3_SCP_RESERVE',
        lane_index: 1,
        priority: 3,
        transit_duration_s: 15.0,
        release_time: 100.0,
        start_time: 102.0,
        arrival_time: 117.0,
        related_rpo_id: 'rpo-uuid-101',
        related_pio_id: 'pio-uuid-202',
      },
    };

    useSimStore.setState({
      selectedEntityId: 'tpo-uuid-101',
      selectedEntityType: 'TPO',
      selectedEntityDetail: baseTpoDetail,
      isLoadingEntityDetail: false,
      lastError: null,
      selectEntity: selectEntitySpy,
    });

    const { rerender } = render(<EntityInspector />);

    expect(screen.getByTestId('entity-type-badge')).toHaveTextContent('TPO');
    expect(screen.getByTestId('entity-title')).toHaveTextContent('TPO-101');
    expect(screen.getByText('ZONE_2_REPACKING')).toBeInTheDocument();
    expect(screen.getByText('ZONE_3_SCP_RESERVE')).toBeInTheDocument();
    expect(screen.getByText('Corridor Lane')).toBeInTheDocument();
    expect(screen.getByTestId('inspector-lane-index')).toHaveTextContent('Lane 2');
    expect(screen.getByText('Priority')).toBeInTheDocument();
    expect(screen.getByText('3')).toBeInTheDocument();
    expect(screen.getByText('Transit Duration')).toBeInTheDocument();
    expect(screen.getByText('15.0s')).toBeInTheDocument();

    fireEvent.click(screen.getByTestId('link-tpo-lu'));
    expect(selectEntitySpy).toHaveBeenCalledWith('LU-TRAY-201', 'LU');

    fireEvent.click(screen.getByTestId('link-related-rpo'));
    expect(selectEntitySpy).toHaveBeenCalledWith('rpo-uuid-101', 'RPO');

    fireEvent.click(screen.getByTestId('link-related-pio'));
    expect(selectEntitySpy).toHaveBeenCalledWith('pio-uuid-202', 'PIO');

    // Zero-indexed lane 0 must render as Lane 1 (not skipped as falsy)
    act(() => {
      useSimStore.setState({
        selectedEntityDetail: {
          ...baseTpoDetail,
          general_info: {
            ...baseTpoDetail.general_info,
            lane_index: 0,
          },
        },
      });
    });
    rerender(<EntityInspector />);
    expect(screen.getByTestId('inspector-lane-index')).toHaveTextContent('Lane 1');

    // Null lane_index should omit Corridor Lane field
    act(() => {
      useSimStore.setState({
        selectedEntityDetail: {
          ...baseTpoDetail,
          general_info: {
            ...baseTpoDetail.general_info,
            lane_index: null,
          },
        },
      });
    });
    rerender(<EntityInspector />);
    expect(screen.queryByTestId('inspector-lane-index')).not.toBeInTheDocument();
  });

  it('test_inspector_renders_rpo_detail', () => {
    const selectEntitySpy = vi.fn();
    const mockRpoDetail: EntityInspectorDetail = {
      entity_id: 'rpo-uuid-5001',
      entity_type: 'RPO',
      name: 'RPO-5001',
      status: 'IN_PROGRESS',
      general_info: {
        rpo_number: 'RPO-5001',
        item_number: 'SKU-404',
        layers_to_repack: 3,
        cases_to_yield: 24,
        source_lu_barcode: 'LU-PAL-001',
        target_station_code: 'RP-ROBOT-01',
        planned_start_time: 50.0,
        planned_finish_time: 110.0,
      },
      packaging_version: {
        pkv_code: 'PKV-404',
        description: 'Snack Boxes',
        cases_per_layer: 8,
        layers_per_pallet: 5,
        total_cases_per_pallet: 40,
        case_weight_kg: 4.5,
        case_volume_m3: 0.025,
      },
    };

    useSimStore.setState({
      selectedEntityId: 'rpo-uuid-5001',
      selectedEntityType: 'RPO',
      selectedEntityDetail: mockRpoDetail,
      isLoadingEntityDetail: false,
      lastError: null,
      selectEntity: selectEntitySpy,
    });

    render(<EntityInspector />);

    expect(screen.getByTestId('entity-type-badge')).toHaveTextContent('RPO');
    expect(screen.getByTestId('entity-title')).toHaveTextContent('RPO-5001');
    expect(screen.getByText('SKU-404')).toBeInTheDocument();
    expect(screen.getByText('Layers to Repack')).toBeInTheDocument();
    expect(screen.getByText('3')).toBeInTheDocument();
    expect(screen.getByText('Yield Cases')).toBeInTheDocument();
    expect(screen.getByText('24')).toBeInTheDocument();

    const pkvSection = screen.getByTestId('section-packaging-spec');
    expect(pkvSection).toBeInTheDocument();
    expect(within(pkvSection).getByText('PKV-404')).toBeInTheDocument();
    expect(within(pkvSection).getByText('Snack Boxes')).toBeInTheDocument();

    fireEvent.click(screen.getByTestId('link-source-lu'));
    expect(selectEntitySpy).toHaveBeenCalledWith('LU-PAL-001', 'LU');

    fireEvent.click(screen.getByTestId('link-target-station'));
    expect(selectEntitySpy).toHaveBeenCalledWith('RP-ROBOT-01', 'STATION');
  });

  it('test_inspector_renders_pio_detail', () => {
    const selectEntitySpy = vi.fn();
    const mockPioDetail: EntityInspectorDetail = {
      entity_id: 'pio-uuid-9001',
      entity_type: 'PIO',
      name: 'PIO-9001',
      status: 'PICKING',
      general_info: {
        pio_number: 'PIO-9001',
        outbound_lu_barcode: 'LU-OUT-9001',
        target_station_code: 'PS-ROBOT-01',
        planned_start_time: 120.0,
        planned_finish_time: 240.0,
        latest_finish_time: 300.0,
        actual_start_time: 125.0,
        actual_finish_time: 230.0,
      },
      cubature: {
        cubature_code: 'EURO_PALLET_STD',
        max_load_volume_m3: 2.0,
        max_weight_kg: 800.0,
      },
      items: [
        {
          line_sequence: 1,
          item_number: 'SKU-101',
          pkv_code: 'PKV-1',
          cases_required: 10,
          cases_allocated_in_reserve: 10,
          cases_picked: 6,
        },
        {
          line_sequence: 2,
          item_number: 'SKU-202',
          pkv_code: 'PKV-2',
          cases_required: 5,
          cases_allocated_in_reserve: 3,
          cases_picked: 0,
        },
      ],
    };

    useSimStore.setState({
      selectedEntityId: 'pio-uuid-9001',
      selectedEntityType: 'PIO',
      selectedEntityDetail: mockPioDetail,
      isLoadingEntityDetail: false,
      lastError: null,
      selectEntity: selectEntitySpy,
    });

    render(<EntityInspector />);

    expect(screen.getByTestId('entity-type-badge')).toHaveTextContent('PIO');
    expect(screen.getByTestId('entity-title')).toHaveTextContent('PIO-9001');

    const cubatureSection = screen.getByTestId('section-cubature');
    expect(cubatureSection).toBeInTheDocument();
    expect(within(cubatureSection).getByText('EURO_PALLET_STD')).toBeInTheDocument();
    expect(within(cubatureSection).getByText('800.0 kg')).toBeInTheDocument();
    expect(within(cubatureSection).getByText('2.000 m³')).toBeInTheDocument();

    const itemsSection = screen.getByTestId('section-items');
    expect(itemsSection).toBeInTheDocument();
    for (const header of ['Seq', 'Item #', 'Req', 'Alloc', 'Picked']) {
      expect(within(itemsSection).getByText(header)).toBeInTheDocument();
    }
    expect(within(itemsSection).getByText('SKU-101')).toBeInTheDocument();
    expect(within(itemsSection).getByText('SKU-202')).toBeInTheDocument();
    expect(within(itemsSection).getByText('6')).toBeInTheDocument();
    expect(within(itemsSection).getByText('3')).toBeInTheDocument();

    fireEvent.click(screen.getByTestId('link-outbound-lu'));
    expect(selectEntitySpy).toHaveBeenCalledWith('LU-OUT-9001', 'LU');

    fireEvent.click(screen.getByTestId('link-target-station'));
    expect(selectEntitySpy).toHaveBeenCalledWith('PS-ROBOT-01', 'STATION');

    const lineageSection = screen.getByTestId('section-order-lineage');
    expect(within(lineageSection).getByText('120.0s')).toBeInTheDocument();
    expect(within(lineageSection).getByText('240.0s')).toBeInTheDocument();
    expect(within(lineageSection).getByText('300.0s')).toBeInTheDocument();
    expect(within(lineageSection).getByText('125.0s')).toBeInTheDocument();
    expect(within(lineageSection).getByText('230.0s')).toBeInTheDocument();
  });

  it('test_inspector_renders_zone_detail', () => {
    const mockZoneDetail: EntityInspectorDetail = {
      entity_id: 'zone-uuid-3',
      entity_type: 'ZONE',
      name: 'PICKING_RESERVE',
      status: '120/500',
      general_info: {
        name: 'PICKING_RESERVE',
        area_type: 'PICKING_RESERVE',
        max_capacity_units: 500,
        current_units_count: 120,
        reserved_inbound_count: 18,
      },
    };

    useSimStore.setState({
      selectedEntityId: 'zone-uuid-3',
      selectedEntityType: 'ZONE',
      selectedEntityDetail: mockZoneDetail,
      isLoadingEntityDetail: false,
      lastError: null,
    });

    render(<EntityInspector />);

    expect(screen.getByTestId('entity-type-badge')).toHaveTextContent('ZONE');
    expect(screen.getByTestId('entity-title')).toHaveTextContent('PICKING_RESERVE');
    expect(screen.getByText('Area Type')).toBeInTheDocument();
    expect(screen.getByText('PICKING_RESERVE', { selector: 'span' })).toBeInTheDocument();
    expect(screen.getByText('Units Count')).toBeInTheDocument();
    expect(screen.getByText('120 / 500')).toBeInTheDocument();
    expect(screen.getByText('Reserved Inbound')).toBeInTheDocument();
    expect(screen.getByText('18')).toBeInTheDocument();
  });

  it('test_inspector_renders_backend_station_lineage_rpo_number', () => {
    const selectEntitySpy = vi.fn();
    const mockStationDetail: EntityInspectorDetail = {
      entity_id: 'sta-uuid-backend-1',
      entity_type: 'STATION',
      name: 'RP-ROBOT-01',
      status: 'BUSY',
      general_info: {
        station_code: 'RP-ROBOT-01',
        station_type: 'REPACKING',
        operator_type: 'ROBOT',
      },
      order_lineage: {
        order_type: 'RPO',
        order_id: 'rpo-backend-uuid-999',
        rpo_number: 'RPO-0042',
        status: 'IN_PROGRESS',
        cases_to_yield: 16,
        layers_completed: 1,
      },
    };

    useSimStore.setState({
      selectedEntityId: 'sta-uuid-backend-1',
      selectedEntityType: 'STATION',
      selectedEntityDetail: mockStationDetail,
      isLoadingEntityDetail: false,
      lastError: null,
      selectEntity: selectEntitySpy,
    });

    const { rerender } = render(<EntityInspector />);

    const lineageSection = screen.getByTestId('section-order-lineage');
    expect(within(lineageSection).getByText('RPO-0042')).toBeInTheDocument();
    expect(
      within(lineageSection).queryByText('rpo-backend-uuid-999')
    ).not.toBeInTheDocument();

    fireEvent.click(screen.getByTestId('btn-inspect-lineage-order'));
    expect(selectEntitySpy).toHaveBeenCalledWith('rpo-backend-uuid-999', 'RPO');

    // Also verify backend pio_number fallback for picking stations
    act(() => {
      useSimStore.setState({
        selectedEntityDetail: {
          ...mockStationDetail,
          name: 'PS-ROBOT-01',
          order_lineage: {
            order_type: 'PIO',
            order_id: 'pio-backend-uuid-888',
            pio_number: 'PIO-0099',
            status: 'PICKING',
          },
        },
      });
    });
    rerender(<EntityInspector />);

    const updatedLineage = screen.getByTestId('section-order-lineage');
    expect(within(updatedLineage).getByText('PIO-0099')).toBeInTheDocument();
    expect(
      within(updatedLineage).queryByText('pio-backend-uuid-888')
    ).not.toBeInTheDocument();

    fireEvent.click(screen.getByTestId('btn-inspect-lineage-order'));
    expect(selectEntitySpy).toHaveBeenCalledWith('pio-backend-uuid-888', 'PIO');
  });

  it('test_inspector_renders_pio_stage_instances_with_rpo_and_tpo_drill_down', () => {
    const selectEntitySpy = vi.fn();
    const mockPioWithStages: EntityInspectorDetail = {
      entity_id: 'pio-uuid-multi',
      entity_type: 'PIO',
      name: 'PIO-9002',
      status: 'IN_PROGRESS',
      general_info: {
        pio_number: 'PIO-9002',
        target_station_code: 'PS-ROBOT-01',
        total_cases_required: 24,
        total_cases_picked: 12,
      },
      order_lineage: {
        planned_start_time: 10.0,
        planned_finish_time: 180.0,
        latest_finish_time: 240.0,
        actual_start_time: 15.0,
        actual_finish_time: null,
        linked_rpos: [
          {
            entity_id: 'rpo-uuid-1',
            rpo_number: 'RPO-000001',
            status: 'COMPLETED',
            target_station_code: 'RS-01',
            layers_to_repack: 2,
            cases_to_yield: 12,
            actual_start_time: 15.0,
            actual_finish_time: 55.0,
          },
          {
            entity_id: 'rpo-uuid-2',
            rpo_number: 'RPO-000002',
            status: 'IN_PROGRESS',
            target_station_code: 'RS-02',
            layers_to_repack: 1,
            cases_to_yield: 8,
            actual_start_time: 25.0,
            actual_finish_time: null,
          },
        ],
        shipping_tpos: [
          {
            entity_id: 'tpo-uuid-10',
            tpo_number: 'TPO-000010',
            status: 'COMPLETED',
            source_zone: 'PS-ROBOT-01',
            target_zone: 'SHIPPING_BUFFER',
            start_time: 140.0,
            arrival_time: 165.0,
          },
          {
            entity_id: 'tpo-uuid-11',
            tpo_number: 'TPO-000011',
            status: 'IN_PROGRESS',
            source_zone: 'PS-ROBOT-01',
            target_zone: 'SHIPPING_BUFFER',
            start_time: 160.0,
            arrival_time: null,
          },
        ],
      },
    };

    useSimStore.setState({
      selectedEntityId: 'pio-uuid-multi',
      selectedEntityType: 'PIO',
      selectedEntityDetail: mockPioWithStages,
      isLoadingEntityDetail: false,
      lastError: null,
      selectEntity: selectEntitySpy,
    });

    render(<EntityInspector />);

    const instancesSection = screen.getByTestId('section-pio-stage-instances');
    expect(instancesSection).toBeInTheDocument();
    expect(within(instancesSection).getByText('Linked RPOs (2)')).toBeInTheDocument();
    expect(within(instancesSection).getByText('Shipping TPOs (2)')).toBeInTheDocument();

    expect(within(instancesSection).getByText('RPO-000001')).toBeInTheDocument();
    expect(within(instancesSection).getByText('RS-01 · 12 cases')).toBeInTheDocument();
    expect(within(instancesSection).getByText('15.0s → 55.0s')).toBeInTheDocument();

    expect(within(instancesSection).getByText('RPO-000002')).toBeInTheDocument();
    expect(within(instancesSection).getByText('RS-02 · 8 cases')).toBeInTheDocument();
    expect(within(instancesSection).getByText('25.0s → --')).toBeInTheDocument();

    expect(within(instancesSection).getByText('TPO-000010')).toBeInTheDocument();
    expect(within(instancesSection).getByText('140.0s → 165.0s')).toBeInTheDocument();
    expect(within(instancesSection).getByText('TPO-000011')).toBeInTheDocument();
    expect(within(instancesSection).getByText('160.0s → --')).toBeInTheDocument();

    fireEvent.click(screen.getByTestId('btn-inspect-pio-rpo-RPO-000001'));
    expect(selectEntitySpy).toHaveBeenCalledWith('rpo-uuid-1', 'RPO');

    fireEvent.click(screen.getByTestId('btn-inspect-pio-rpo-RPO-000002'));
    expect(selectEntitySpy).toHaveBeenCalledWith('rpo-uuid-2', 'RPO');

    fireEvent.click(screen.getByTestId('btn-inspect-pio-tpo-TPO-000010'));
    expect(selectEntitySpy).toHaveBeenCalledWith('tpo-uuid-10', 'TPO');

    fireEvent.click(screen.getByTestId('btn-inspect-pio-tpo-TPO-000011'));
    expect(selectEntitySpy).toHaveBeenCalledWith('tpo-uuid-11', 'TPO');
  });
});
