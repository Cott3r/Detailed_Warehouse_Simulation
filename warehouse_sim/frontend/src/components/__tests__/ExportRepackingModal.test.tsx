// @vitest-environment jsdom
import '@testing-library/jest-dom/vitest';
import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest';
import { render, screen, fireEvent, cleanup, waitFor, act } from '@testing-library/react';
import { ExportRepackingModal } from '../ExportRepackingModal';
import { useSimStore } from '../../store/useSimStore';
import { api } from '../../services/api';
import type {
  RepackingExportOptions,
  RepackingExportResult,
  StationCardState,
  WarehouseSnapshotPayload,
} from '../../types/warehouse';

function makeRepackingStations(count: number): StationCardState[] {
  return Array.from({ length: count }, (_, idx) => ({
    station_id: `RS-ROBOT-0${idx + 1}`,
    station_code: `RS-0${idx + 1}`,
    station_type: 'REPACKING',
    operator_type: 'ROBOT',
    status: 'IDLE',
    progress_completed: 0,
    progress_total: 0,
    progress_pct: 0,
  }));
}

const mockSnapshot: WarehouseSnapshotPayload = {
  profile_id: 'default_warehouse',
  profile_name: 'default_warehouse',
  state_id: 'state-uuid-1',
  state_name: 'Default State',
  mode: 'LIVE',
  run_status: 'PAUSED',
  sim_time: 120.0,
  sim_time_formatted: '00:02:00',
  speed_multiplier: 1.0,
  high_speed_aggregation_active: false,
  high_bay_zone: {
    zone_id: 'ZONE_1_HIGH_BAY',
    total_pallets: 100,
    full_pallets_count: 80,
    partial_pallets_count: 20,
    total_cases: 4000,
    active_sku_count: 24,
    sku_breakdown: [],
    sample_lus: [],
  },
  repacking_stations: makeRepackingStations(5),
  scp_reserve_zone: {
    zone_id: 'ZONE_3_SCP_RESERVE',
    current_trays: 120,
    inbound_reserved_trays: 10,
    max_trays: 200,
    utilization_pct: 60.0,
    hours_of_supply: 2.5,
    target_hours_of_supply: 2.0,
    health_level: 'EMERALD',
    sku_tray_counts: {},
    sample_trays: [],
  },
  picking_stations: [],
  shipping_buffer_zone: {
    zone_id: 'ZONE_5_SHIPPING_BUFFER',
    completed_pallets_count: 5,
    total_cases_shipped: 250,
    on_time_pct: 100.0,
    outbound_pallets: [],
  },
  corridors: {
    CORRIDOR_A_FORWARD: {} as any,
    CORRIDOR_A_RETURN: {} as any,
    CORRIDOR_B: {} as any,
    CORRIDOR_C: {} as any,
    CORRIDOR_D: {} as any,
  },
};

describe('ExportRepackingModal Component', () => {
  let setExportModalOpenSpy: ReturnType<typeof vi.fn<[boolean], void>>;
  let exportRepackingYamlSpy: ReturnType<
    typeof vi.fn<[RepackingExportOptions?], Promise<RepackingExportResult>>
  >;

  beforeEach(() => {
    setExportModalOpenSpy = vi.fn<[boolean], void>();
    exportRepackingYamlSpy = vi
      .fn<[RepackingExportOptions?], Promise<RepackingExportResult>>()
      .mockResolvedValue({
        yamlContent: 'run_metadata:\n  run_id: default_warehouse_Default_State_t120s\n',
        filename: 'default_warehouse_Default_State_t120s.yaml',
      });

    useSimStore.setState({
      isExportModalOpen: true,
      isExportingYaml: false,
      activeProfileId: 'default_warehouse',
      activeStateId: 'state-uuid-1',
      snapshot: mockSnapshot,
      mode: 'LIVE',
      replaySimTime: null,
      catalogTotalCount: 24,
      setExportModalOpen: setExportModalOpenSpy,
      exportRepackingYaml: exportRepackingYamlSpy,
    });
  });

  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it('returns null when isExportModalOpen is false', () => {
    useSimStore.setState({ isExportModalOpen: false });

    const { container } = render(<ExportRepackingModal />);
    expect(container.firstChild).toBeNull();
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(screen.queryByTestId('export-repacking-modal')).not.toBeInTheDocument();
  });

  it('renders dialog in LIVE mode with profile, state, LIVE badge, sim_time_formatted, S, and A', () => {
    render(<ExportRepackingModal />);

    const dialog = screen.getByRole('dialog');
    expect(dialog).toBeInTheDocument();
    expect(dialog).toHaveAttribute('aria-modal', 'true');
    expect(screen.getByTestId('export-modal-profile')).toHaveTextContent('default_warehouse');
    expect(screen.getByTestId('export-modal-state')).toHaveTextContent('Default State');
    expect(screen.getByTestId('export-modal-mode-badge')).toHaveTextContent('LIVE');
    expect(screen.getByTestId('export-modal-sim-time')).toHaveTextContent('00:02:00');
    expect(screen.getByTestId('export-modal-capacity-s')).toHaveTextContent('200 trays');
    expect(screen.getByTestId('export-modal-stations-a')).toHaveTextContent('5 stations');
  });

  it('renders dialog in REPLAY mode showing REPLAY badge and scrubbed timestamp including 00:00:00', () => {
    useSimStore.setState({
      mode: 'REPLAY',
      replaySimTime: 185,
    });

    const { rerender } = render(<ExportRepackingModal />);
    expect(screen.getByTestId('export-modal-mode-badge')).toHaveTextContent('REPLAY');
    expect(screen.getByTestId('export-modal-sim-time')).toHaveTextContent('00:03:05');

    act(() => {
      useSimStore.setState({ replaySimTime: 0 });
    });
    rerender(<ExportRepackingModal />);
    expect(screen.getByTestId('export-modal-mode-badge')).toHaveTextContent('REPLAY');
    expect(screen.getByTestId('export-modal-sim-time')).toHaveTextContent('00:00:00');
  });

  it('submits default Section 5.1 export options, triggers YAML download, and displays success banner', async () => {
    const downloadSpy = vi
      .spyOn(api, 'triggerYamlFileDownload')
      .mockImplementation(() => {});

    render(<ExportRepackingModal />);

    await act(async () => {
      fireEvent.click(screen.getByTestId('export-submit-btn'));
    });

    expect(exportRepackingYamlSpy).toHaveBeenCalledTimes(1);
    expect(exportRepackingYamlSpy).toHaveBeenCalledWith({
      tBucketDuration: 15,
      tMax: 4,
      solverStrategy: 'MILP',
      timeLimitSeconds: 60,
      w1: 0.4,
      w2: 0.3,
      w3: 0.2,
      w4: 0.1,
      alpha1NormalPenalty: 0.1,
      alpha2SafetyPenalty: 5.0,
      strictDeadlineMode: false,
      demandTimeBasis: 'planned_start_time',
      includeDerivedFields: false,
      onlyActiveItems: false,
    });

    expect(downloadSpy).toHaveBeenCalledWith(
      'run_metadata:\n  run_id: default_warehouse_Default_State_t120s\n',
      'default_warehouse_Default_State_t120s.yaml',
    );
    expect(screen.getByTestId('export-modal-success-banner')).toHaveTextContent(
      'default_warehouse_Default_State_t120s.yaml',
    );
  });

  it('submits custom horizon, capacity, policy, solver, run_id, and scope values accurately', async () => {
    const downloadSpy = vi
      .spyOn(api, 'triggerYamlFileDownload')
      .mockImplementation(() => {});
    exportRepackingYamlSpy.mockResolvedValueOnce({
      yamlContent: 'run_metadata:\n  run_id: custom_run_42\n',
      filename: 'custom_run_42.yaml',
    });

    render(<ExportRepackingModal />);

    fireEvent.change(screen.getByTestId('export-t-bucket-duration-input'), {
      target: { value: '30' },
    });
    fireEvent.change(screen.getByTestId('export-t-max-input'), {
      target: { value: '6' },
    });
    expect(screen.getByTestId('export-horizon-summary')).toHaveTextContent(
      '180.0 min total horizon across 6 buckets',
    );

    fireEvent.change(screen.getByTestId('export-demand-time-basis-select'), {
      target: { value: 'latest_finish_time' },
    });
    fireEvent.click(screen.getByTestId('export-only-active-items-checkbox'));
    fireEvent.click(screen.getByTestId('export-include-derived-fields-checkbox'));

    fireEvent.change(screen.getByTestId('export-safety-limit-input'), {
      target: { value: '150' },
    });
    fireEvent.change(screen.getByTestId('export-station-spread-input'), {
      target: { value: '2' },
    });
    fireEvent.change(screen.getByTestId('export-solver-strategy-input'), {
      target: { value: 'BASELINE' },
    });
    fireEvent.change(screen.getByTestId('export-time-limit-input'), {
      target: { value: '120' },
    });
    fireEvent.change(screen.getByTestId('export-run-id-input'), {
      target: { value: 'custom_run_42' },
    });
    fireEvent.change(screen.getByTestId('export-w1-input'), {
      target: { value: '0.5' },
    });
    fireEvent.change(screen.getByTestId('export-w2-input'), {
      target: { value: '0.2' },
    });
    fireEvent.change(screen.getByTestId('export-w3-input'), {
      target: { value: '0.2' },
    });
    fireEvent.change(screen.getByTestId('export-w4-input'), {
      target: { value: '0.1' },
    });
    fireEvent.change(screen.getByTestId('export-alpha1-input'), {
      target: { value: '0.25' },
    });
    fireEvent.change(screen.getByTestId('export-alpha2-input'), {
      target: { value: '8.5' },
    });
    fireEvent.click(screen.getByTestId('export-strict-deadline-checkbox'));

    await act(async () => {
      fireEvent.click(screen.getByTestId('export-submit-btn'));
    });

    expect(exportRepackingYamlSpy).toHaveBeenCalledWith({
      tBucketDuration: 30,
      tMax: 6,
      safetyLimitSLim: 150,
      maxStationSpreadZDelta: 2,
      solverStrategy: 'BASELINE',
      timeLimitSeconds: 120,
      runId: 'custom_run_42',
      w1: 0.5,
      w2: 0.2,
      w3: 0.2,
      w4: 0.1,
      alpha1NormalPenalty: 0.25,
      alpha2SafetyPenalty: 8.5,
      strictDeadlineMode: true,
      demandTimeBasis: 'latest_finish_time',
      includeDerivedFields: true,
      onlyActiveItems: true,
    });
    expect(downloadSpy).toHaveBeenCalledWith(
      'run_metadata:\n  run_id: custom_run_42\n',
      'custom_run_42.yaml',
    );
    expect(screen.getByTestId('export-modal-success-banner')).toHaveTextContent(
      'custom_run_42.yaml',
    );
  });

  it('blocks submission with ERR_WEIGHT_NORMALIZATION when weights do not sum to 1.0', async () => {
    render(<ExportRepackingModal />);

    fireEvent.change(screen.getByTestId('export-w1-input'), {
      target: { value: '0.9' },
    });

    await act(async () => {
      fireEvent.click(screen.getByTestId('export-submit-btn'));
    });

    expect(screen.getByTestId('export-modal-error-banner')).toHaveTextContent(
      'ERR_WEIGHT_NORMALIZATION',
    );
    expect(exportRepackingYamlSpy).not.toHaveBeenCalled();
  });

  it('blocks submission with ERR_CONVEX_PENALTY when alpha1 >= alpha2', async () => {
    render(<ExportRepackingModal />);

    fireEvent.change(screen.getByTestId('export-alpha1-input'), {
      target: { value: '5.0' },
    });
    fireEvent.change(screen.getByTestId('export-alpha2-input'), {
      target: { value: '5.0' },
    });

    await act(async () => {
      fireEvent.click(screen.getByTestId('export-submit-btn'));
    });

    expect(screen.getByTestId('export-modal-error-banner')).toHaveTextContent(
      'ERR_CONVEX_PENALTY',
    );
    expect(exportRepackingYamlSpy).not.toHaveBeenCalled();
  });

  it('blocks submission with ERR_CAPACITY_CONSISTENCY when safety_limit_s_lim >= totalCapacityS', async () => {
    render(<ExportRepackingModal />);

    fireEvent.change(screen.getByTestId('export-safety-limit-input'), {
      target: { value: '200' },
    });

    await act(async () => {
      fireEvent.click(screen.getByTestId('export-submit-btn'));
    });

    expect(screen.getByTestId('export-modal-error-banner')).toHaveTextContent(
      'ERR_CAPACITY_CONSISTENCY',
    );
    expect(exportRepackingYamlSpy).not.toHaveBeenCalled();
  });

  it('blocks submission when max_station_spread_z_delta > maxStationsA', async () => {
    render(<ExportRepackingModal />);

    fireEvent.change(screen.getByTestId('export-station-spread-input'), {
      target: { value: '6' },
    });

    await act(async () => {
      fireEvent.click(screen.getByTestId('export-submit-btn'));
    });

    expect(screen.getByTestId('export-modal-error-banner')).toHaveTextContent(
      'max_station_spread_z_delta',
    );
    expect(exportRepackingYamlSpy).not.toHaveBeenCalled();
  });

  it('surfaces server-side 422 rejection message in error banner without triggering download', async () => {
    const downloadSpy = vi
      .spyOn(api, 'triggerYamlFileDownload')
      .mockImplementation(() => {});
    exportRepackingYamlSpy.mockRejectedValueOnce(
      new Error('ERR_STRICT_DEADLINE_INFEASIBLE: Cumulative demand exceeds cumulative supply in bucket 1.'),
    );

    render(<ExportRepackingModal />);

    fireEvent.click(screen.getByTestId('export-strict-deadline-checkbox'));
    await act(async () => {
      fireEvent.click(screen.getByTestId('export-submit-btn'));
    });

    await waitFor(() => {
      expect(screen.getByTestId('export-modal-error-banner')).toHaveTextContent(
        'ERR_STRICT_DEADLINE_INFEASIBLE',
      );
    });
    expect(downloadSpy).not.toHaveBeenCalled();
  });

  it('closes on close button, backdrop click, or Escape key, and resets defaults / toggles advanced panel', () => {
    render(<ExportRepackingModal />);

    // Collapse and re-expand advanced parameters
    expect(screen.getByTestId('export-safety-limit-input')).toBeInTheDocument();
    fireEvent.click(screen.getByTestId('export-advanced-toggle-btn'));
    expect(screen.queryByTestId('export-safety-limit-input')).not.toBeInTheDocument();
    fireEvent.click(screen.getByTestId('export-advanced-toggle-btn'));
    expect(screen.getByTestId('export-safety-limit-input')).toBeInTheDocument();

    // Edit field and reset defaults
    fireEvent.change(screen.getByTestId('export-t-max-input'), {
      target: { value: '12' },
    });
    expect(screen.getByTestId('export-t-max-input')).toHaveValue(12);
    fireEvent.click(screen.getByTestId('export-reset-defaults-btn'));
    expect(screen.getByTestId('export-t-max-input')).toHaveValue(4);

    // Close button
    fireEvent.click(screen.getByTestId('export-modal-close-btn'));
    expect(setExportModalOpenSpy).toHaveBeenCalledWith(false);

    // Backdrop click
    setExportModalOpenSpy.mockClear();
    fireEvent.click(screen.getByTestId('export-repacking-modal'));
    expect(setExportModalOpenSpy).toHaveBeenCalledWith(false);

    // Escape key
    setExportModalOpenSpy.mockClear();
    fireEvent.keyDown(window, { key: 'Escape' });
    expect(setExportModalOpenSpy).toHaveBeenCalledWith(false);
  });
});
