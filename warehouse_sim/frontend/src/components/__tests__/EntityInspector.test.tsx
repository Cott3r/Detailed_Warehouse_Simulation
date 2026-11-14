import { describe, it, expect, beforeEach, vi } from 'vitest';
import { render, screen, fireEvent } from '@testing-library/react';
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
});
