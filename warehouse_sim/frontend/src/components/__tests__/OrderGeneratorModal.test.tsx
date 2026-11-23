import { describe, it, expect, beforeEach, vi } from 'vitest';
import { render, screen, fireEvent, act } from '@testing-library/react';
import { OrderGeneratorModal } from '../OrderGeneratorModal';
import { useSimStore } from '../../store/useSimStore';
import type {
  PIOConfigResponse,
  StationCardState,
  WarehouseSnapshotPayload,
} from '../../types/warehouse';

function createMockOrdersConfig(
  overrides: Partial<PIOConfigResponse> = {},
): PIOConfigResponse {
  return {
    profile_id: 'default_warehouse',
    state_id: 'state_01',
    sim_time: 120,
    auto_generate_pios: true,
    auto_mode: 'statistical',
    auto_wave_batch_size: 8,
    order_arrival_interval_s: 120,
    strategy_name: 'abc_velocity_weighted',
    avg_items_needed_per_order: 6.5,
    sku_count_distribution: 'NORMAL',
    avg_cases_per_item: 5.5,
    cases_per_item_distribution: 'FIXED',
    simultaneous_items_picked: 4,
    planned_start_lead_time_s: 450,
    staging_slack_time_s: 1200,
    target_outbound_cubature: 'CUB-EURO-PALLET-STD',
    random_seed: 42,
    custom_options: {},
    exact_orders: [],
    exact_wave_queue: [],
    queue_exhausted_behavior: 'stop',
    exact_wave_cursor: 0,
    remaining_exact_waves: 0,
    next_wave_sim_time: 240,
    target_cubature: {
      name: 'CUB-EURO-PALLET-STD',
      loading_aid_code: 'PALLET',
      max_load_volume_m3: 1.5,
      max_weight_kg: 1000,
    },
    available_items: [
      {
        item_number: 'SKU-1001',
        name: 'Sparkling Water',
        abc_class: 'A',
        weight_kg_per_case: 10,
        default_pkv_code: 'PKV-1',
        cases_per_layer: 8,
        layers_per_pallet: 5,
        case_volume_m3: 0.025,
      },
      {
        item_number: 'SKU-2002',
        name: 'Whole Milk',
        abc_class: 'B',
        weight_kg_per_case: 12,
        default_pkv_code: 'PKV-2',
        cases_per_layer: 6,
        layers_per_pallet: 4,
        case_volume_m3: 0.03,
      },
    ],
    snapshot: null,
    ...overrides,
  };
}

describe('OrderGeneratorModal Component', () => {
  beforeEach(() => {
    useSimStore.setState({
      isOrderModalOpen: false,
      orderModalTab: 'manual',
      activeProfileId: null,
      ordersConfig: null,
      snapshot: null,
      isLoadingOrdersConfig: false,
      isUpdatingOrdersConfig: false,
      setOrderModalOpen: vi.fn(),
      generateOrders: vi.fn(),
      fetchOrdersConfig: vi.fn().mockResolvedValue(null),
      updateOrdersConfig: vi.fn(),
      lastError: null,
    });
  });

  it('test_modal_hidden_when_closed: does not render anything when isOrderModalOpen is false', () => {
    useSimStore.setState({ isOrderModalOpen: false });
    render(<OrderGeneratorModal />);

    expect(
      screen.queryByText(/generate picking orders/i)
    ).not.toBeInTheDocument();
    expect(
      screen.queryByTestId('order-generator-modal-backdrop')
    ).not.toBeInTheDocument();
  });

  it('test_modal_renders_with_defaults_when_open: renders title, description, and default bounds', () => {
    useSimStore.setState({ isOrderModalOpen: true });
    render(<OrderGeneratorModal />);

    // Header & Description
    expect(
      screen.getByText('Generate Picking Orders (PIO Batch)')
    ).toBeInTheDocument();
    expect(
      screen.getByText(/Configure stochastic arrival and line composition overrides/i)
    ).toBeInTheDocument();

    // Default Numeric Inputs
    const countInput = screen.getByLabelText('Order Count (PIOs)') as HTMLInputElement;
    const avgItemsInput = screen.getByLabelText('Avg SKUs per Order') as HTMLInputElement;
    const simultaneousInput = screen.getByLabelText(
      'Simultaneous Items Picked'
    ) as HTMLInputElement;
    const avgCasesInput = screen.getByLabelText('Avg Cases per SKU') as HTMLInputElement;

    expect(countInput.value).toBe('5');
    expect(avgItemsInput.value).toBe('4');
    expect(simultaneousInput.value).toBe('2');
    expect(avgCasesInput.value).toBe('3');

    // Default Slider Inputs
    const countSlider = screen.getByLabelText('Order Count slider') as HTMLInputElement;
    const avgItemsSlider = screen.getByLabelText(
      'Avg SKUs per Order slider'
    ) as HTMLInputElement;
    const simultaneousSlider = screen.getByLabelText(
      'Simultaneous Items Picked slider'
    ) as HTMLInputElement;
    const avgCasesSlider = screen.getByLabelText(
      'Avg Cases per SKU slider'
    ) as HTMLInputElement;

    expect(countSlider.value).toBe('5');
    expect(avgItemsSlider.value).toBe('4');
    expect(simultaneousSlider.value).toBe('2');
    expect(avgCasesSlider.value).toBe('3');
  });

  it('test_numeric_and_slider_synchronization: synchronizes sliders, numeric inputs, and reset button', () => {
    useSimStore.setState({ isOrderModalOpen: true });
    render(<OrderGeneratorModal />);

    const countInput = screen.getByLabelText('Order Count (PIOs)') as HTMLInputElement;
    const countSlider = screen.getByLabelText('Order Count slider') as HTMLInputElement;

    // Change numeric -> updates slider
    fireEvent.change(countInput, { target: { value: '12' } });
    expect(countInput.value).toBe('12');
    expect(countSlider.value).toBe('12');

    // Change slider -> updates numeric
    fireEvent.change(countSlider, { target: { value: '25' } });
    expect(countInput.value).toBe('25');
    expect(countSlider.value).toBe('25');

    // Change float input: avg SKUs
    const avgItemsInput = screen.getByLabelText('Avg SKUs per Order') as HTMLInputElement;
    const avgItemsSlider = screen.getByLabelText(
      'Avg SKUs per Order slider'
    ) as HTMLInputElement;
    fireEvent.change(avgItemsInput, { target: { value: '8.5' } });
    expect(avgItemsInput.value).toBe('8.5');
    expect(avgItemsSlider.value).toBe('8.5');

    // Change simultaneous items picked slider
    const simultaneousInput = screen.getByLabelText(
      'Simultaneous Items Picked'
    ) as HTMLInputElement;
    const simultaneousSlider = screen.getByLabelText(
      'Simultaneous Items Picked slider'
    ) as HTMLInputElement;
    fireEvent.change(simultaneousSlider, { target: { value: '6' } });
    expect(simultaneousInput.value).toBe('6');
    expect(simultaneousSlider.value).toBe('6');

    // Change avg cases per SKU
    const avgCasesInput = screen.getByLabelText('Avg Cases per SKU') as HTMLInputElement;
    const avgCasesSlider = screen.getByLabelText(
      'Avg Cases per SKU slider'
    ) as HTMLInputElement;
    fireEvent.change(avgCasesSlider, { target: { value: '7.5' } });
    expect(avgCasesInput.value).toBe('7.5');
    expect(avgCasesSlider.value).toBe('7.5');

    // Click Reset to Defaults
    const resetBtn = screen.getByRole('button', { name: /reset to defaults/i });
    fireEvent.click(resetBtn);

    expect(countInput.value).toBe('5');
    expect(countSlider.value).toBe('5');
    expect(avgItemsInput.value).toBe('4');
    expect(avgItemsSlider.value).toBe('4');
    expect(simultaneousInput.value).toBe('2');
    expect(simultaneousSlider.value).toBe('2');
    expect(avgCasesInput.value).toBe('3');
    expect(avgCasesSlider.value).toBe('3');
  });

  it('test_successful_submission: submits parameters, calls generateOrders, and displays PIO badges', async () => {
    const mockGenerateOrders = vi.fn().mockResolvedValue({
      generated_count: 3,
      pio_numbers: ['PIO-0001', 'PIO-0002', 'PIO-0003'],
      snapshot: {} as WarehouseSnapshotPayload,
    });
    const setOrderModalOpenSpy = vi.fn();

    useSimStore.setState({
      isOrderModalOpen: true,
      setOrderModalOpen: setOrderModalOpenSpy,
      generateOrders: mockGenerateOrders,
    });

    render(<OrderGeneratorModal />);

    // Change count to 3 and avg SKUs to 5.5
    fireEvent.change(screen.getByLabelText('Order Count (PIOs)'), {
      target: { value: '3' },
    });
    fireEvent.change(screen.getByLabelText('Avg SKUs per Order'), {
      target: { value: '5.5' },
    });

    const submitBtn = screen.getByRole('button', { name: /generate wave/i });
    await act(async () => {
      fireEvent.click(submitBtn);
    });

    expect(mockGenerateOrders).toHaveBeenCalledWith({
      count: 3,
      avg_items_needed: 5.5,
      simultaneous_items_picked: 2,
      avg_cases_per_item: 3,
    });

    // Check success summary view
    expect(
      screen.getByText(/successfully generated 3 picking orders/i)
    ).toBeInTheDocument();
    expect(screen.getByText('PIO-0001')).toBeInTheDocument();
    expect(screen.getByText('PIO-0002')).toBeInTheDocument();
    expect(screen.getByText('PIO-0003')).toBeInTheDocument();

    const badges = screen.getAllByTestId('pio-badge');
    expect(badges).toHaveLength(3);

    // Clicking Done closes modal
    const doneBtn = screen.getByRole('button', { name: /done/i });
    fireEvent.click(doneBtn);
    expect(setOrderModalOpenSpy).toHaveBeenCalledWith(false);
  });

  it('test_submission_failure_displays_error_in_modal: displays error banner without unmounting modal', async () => {
    const mockGenerateOrders = vi
      .fn()
      .mockRejectedValue(new Error('High Bay stockout for SKU-402: insufficient cases available'));

    useSimStore.setState({
      isOrderModalOpen: true,
      generateOrders: mockGenerateOrders,
    });

    render(<OrderGeneratorModal />);

    const submitBtn = screen.getByRole('button', { name: /generate wave/i });
    await act(async () => {
      fireEvent.click(submitBtn);
    });

    expect(mockGenerateOrders).toHaveBeenCalledTimes(1);

    // Error banner is visible
    const alertBanner = screen.getByTestId('modal-error-banner');
    expect(alertBanner).toBeInTheDocument();
    expect(
      screen.getByText(/High Bay stockout for SKU-402: insufficient cases available/i)
    ).toBeInTheDocument();

    // Modal dialog and form controls remain mounted and accessible for retry
    expect(screen.getByLabelText('Order Count (PIOs)')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /generate wave/i })).toBeInTheDocument();
  });

  it('test_modal_dismissal: dismisses modal on Cancel, Close button, backdrop click, and Escape key', () => {
    const setOrderModalOpenSpy = vi.fn();
    useSimStore.setState({
      isOrderModalOpen: true,
      setOrderModalOpen: setOrderModalOpenSpy,
    });

    const { unmount } = render(<OrderGeneratorModal />);

    // 1. Cancel button
    const cancelBtn = screen.getByRole('button', { name: /cancel/i });
    fireEvent.click(cancelBtn);
    expect(setOrderModalOpenSpy).toHaveBeenCalledWith(false);

    // 2. Close button (X)
    setOrderModalOpenSpy.mockClear();
    const closeBtn = screen.getByRole('button', { name: /close modal/i });
    fireEvent.click(closeBtn);
    expect(setOrderModalOpenSpy).toHaveBeenCalledWith(false);

    // 3. Backdrop click
    setOrderModalOpenSpy.mockClear();
    const backdrop = screen.getByTestId('order-generator-modal-backdrop');
    fireEvent.click(backdrop);
    expect(setOrderModalOpenSpy).toHaveBeenCalledWith(false);

    // 4. Escape key
    setOrderModalOpenSpy.mockClear();
    fireEvent.keyDown(window, { key: 'Escape', code: 'Escape' });
    expect(setOrderModalOpenSpy).toHaveBeenCalledWith(false);

    unmount();
  });

  it('test_fetch_orders_config_on_open_with_active_profile: calls fetchOrdersConfig only when activeProfileId is set', () => {
    const fetchOrdersConfigSpy = vi.fn().mockResolvedValue(null);

    useSimStore.setState({
      isOrderModalOpen: true,
      activeProfileId: null,
      fetchOrdersConfig: fetchOrdersConfigSpy,
    });

    const { unmount } = render(<OrderGeneratorModal />);
    expect(fetchOrdersConfigSpy).not.toHaveBeenCalled();
    unmount();

    useSimStore.setState({
      isOrderModalOpen: true,
      activeProfileId: 'default_warehouse',
      fetchOrdersConfig: fetchOrdersConfigSpy,
    });

    render(<OrderGeneratorModal />);
    expect(fetchOrdersConfigSpy).toHaveBeenCalledTimes(1);
  });

  it('test_manual_statistical_fallback_when_active_strategy_is_exact: passes mode statistical without advanced overrides', async () => {
    const mockGenerateOrders = vi.fn().mockResolvedValue({
      generated_count: 5,
      pio_numbers: ['PIO-0101'],
      snapshot: {} as WarehouseSnapshotPayload,
    });

    useSimStore.setState({
      isOrderModalOpen: true,
      ordersConfig: createMockOrdersConfig({ strategy_name: 'exact_orders' }),
      generateOrders: mockGenerateOrders,
    });

    render(<OrderGeneratorModal />);

    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: /generate wave/i }));
    });

    expect(mockGenerateOrders).toHaveBeenCalledWith({
      count: 5,
      avg_items_needed: 4,
      simultaneous_items_picked: 2,
      avg_cases_per_item: 3,
      mode: 'statistical',
    });
  });

  it('test_manual_advanced_statistical_overrides_and_load_defaults: submits advanced statistical fields and loads active config defaults', async () => {
    const mockGenerateOrders = vi.fn().mockResolvedValue({
      generated_count: 5,
      pio_numbers: ['PIO-0201', 'PIO-0202'],
      snapshot: {} as WarehouseSnapshotPayload,
    });
    const mockConfig = createMockOrdersConfig();

    useSimStore.setState({
      isOrderModalOpen: true,
      ordersConfig: mockConfig,
      generateOrders: mockGenerateOrders,
    });

    render(<OrderGeneratorModal />);

    // Expand Advanced Strategy & Timing
    const advancedToggle = screen.getByTestId('toggle-advanced-statistical');
    expect(advancedToggle).toHaveAttribute('aria-expanded', 'false');
    fireEvent.click(advancedToggle);
    expect(advancedToggle).toHaveAttribute('aria-expanded', 'true');

    fireEvent.change(screen.getByLabelText('Strategy'), {
      target: { value: 'abc_velocity_weighted' },
    });
    fireEvent.change(screen.getByLabelText('SKU Count Distribution'), {
      target: { value: 'FIXED' },
    });
    fireEvent.change(screen.getByLabelText('Cases per SKU Distribution'), {
      target: { value: 'UNIFORM' },
    });
    fireEvent.change(screen.getByLabelText('Planned Start Lead Time (s)'), {
      target: { value: '300' },
    });
    fireEvent.change(screen.getByLabelText('Staging Slack Time (s)'), {
      target: { value: '900' },
    });

    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: /generate wave/i }));
    });

    expect(mockGenerateOrders).toHaveBeenCalledWith({
      count: 5,
      avg_items_needed: 4,
      simultaneous_items_picked: 2,
      avg_cases_per_item: 3,
      mode: 'statistical',
      strategy_name: 'abc_velocity_weighted',
      sku_count_distribution: 'FIXED',
      cases_per_item_distribution: 'UNIFORM',
      planned_start_lead_time_s: 300,
      staging_slack_time_s: 900,
    });

    // Return to form via Generate More and test Load Active Config Defaults
    fireEvent.click(screen.getByRole('button', { name: /generate more/i }));
    fireEvent.click(screen.getByTestId('load-active-config-defaults-btn'));

    expect((screen.getByLabelText('Order Count (PIOs)') as HTMLInputElement).value).toBe('8');
    expect((screen.getByLabelText('Avg SKUs per Order') as HTMLInputElement).value).toBe('6.5');
    expect(
      (screen.getByLabelText('Simultaneous Items Picked') as HTMLInputElement).value,
    ).toBe('4');
    expect((screen.getByLabelText('Avg Cases per SKU') as HTMLInputElement).value).toBe('5.5');
    expect((screen.getByLabelText('Strategy') as HTMLSelectElement).value).toBe(
      'abc_velocity_weighted',
    );
    expect(
      (screen.getByLabelText('SKU Count Distribution') as HTMLSelectElement).value,
    ).toBe('NORMAL');
    expect(
      (screen.getByLabelText('Cases per SKU Distribution') as HTMLSelectElement).value,
    ).toBe('FIXED');
    expect(
      (screen.getByLabelText('Planned Start Lead Time (s)') as HTMLInputElement).value,
    ).toBe('450');
    expect(
      (screen.getByLabelText('Staging Slack Time (s)') as HTMLInputElement).value,
    ).toBe('1200');

    // Reset to Defaults restores original 5, 4, 2, 3 and collapses overrides
    fireEvent.click(screen.getByRole('button', { name: /reset to defaults/i }));
    expect((screen.getByLabelText('Order Count (PIOs)') as HTMLInputElement).value).toBe('5');
    expect((screen.getByLabelText('Avg SKUs per Order') as HTMLInputElement).value).toBe('4');
    expect(
      (screen.getByLabelText('Simultaneous Items Picked') as HTMLInputElement).value,
    ).toBe('2');
    expect((screen.getByLabelText('Avg Cases per SKU') as HTMLInputElement).value).toBe('3');
    expect(screen.queryByTestId('advanced-statistical-panel')).not.toBeInTheDocument();
  });

  it('test_manual_exact_orders_submission_and_badges: switches to Exact Orders, builds multi-line/multi-order wave, and renders PIO badges', async () => {
    const mockGenerateOrders = vi.fn().mockResolvedValue({
      generated_count: 2,
      pio_numbers: ['PIO-9001', 'PIO-9002'],
      snapshot: {} as WarehouseSnapshotPayload,
    });

    useSimStore.setState({
      isOrderModalOpen: true,
      ordersConfig: createMockOrdersConfig(),
      generateOrders: mockGenerateOrders,
    });

    render(<OrderGeneratorModal />);

    fireEvent.click(screen.getByTestId('manual-mode-exact'));

    // Order #1 Line #1 auto-fills first catalog SKU ('SKU-1001')
    expect((screen.getByLabelText('Order 1 Line 1 SKU') as HTMLSelectElement).value).toBe(
      'SKU-1001',
    );
    fireEvent.change(screen.getByLabelText('Order 1 Line 1 Cases'), {
      target: { value: '4' },
    });

    // Add 2nd SKU line to Order #1
    fireEvent.click(screen.getByRole('button', { name: /add sku line/i }));
    fireEvent.change(screen.getByLabelText('Order 1 Line 2 SKU'), {
      target: { value: 'SKU-2002' },
    });
    fireEvent.change(screen.getByLabelText('Order 1 Line 2 Cases'), {
      target: { value: '6' },
    });

    // Add Order #2
    fireEvent.click(screen.getByTestId('manual-exact-add-order'));
    fireEvent.change(screen.getByLabelText('Order 2 Line 1 SKU'), {
      target: { value: 'SKU-2002' },
    });
    fireEvent.change(screen.getByLabelText('Order 2 Line 1 Cases'), {
      target: { value: '3' },
    });

    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: /generate wave/i }));
    });

    expect(mockGenerateOrders).toHaveBeenCalledTimes(1);
    const submittedPayload = mockGenerateOrders.mock.calls[0][0];
    expect(submittedPayload).toEqual({
      mode: 'exact',
      exact_orders: [
        {
          lines: [
            { item_number: 'SKU-1001', cases_needed: 4 },
            { item_number: 'SKU-2002', cases_needed: 6 },
          ],
        },
        {
          lines: [{ item_number: 'SKU-2002', cases_needed: 3 }],
        },
      ],
    });
    expect(submittedPayload).not.toHaveProperty('count');

    expect(
      screen.getByText(/successfully generated 2 picking orders/i),
    ).toBeInTheDocument();
    expect(screen.getByText('PIO-9001')).toBeInTheDocument();
    expect(screen.getByText('PIO-9002')).toBeInTheDocument();
    expect(screen.getAllByTestId('pio-badge')).toHaveLength(2);
  });

  it('test_manual_exact_orders_validation_and_server_error: blocks invalid drafts client-side and keeps form mounted on server error', async () => {
    const mockGenerateOrders = vi
      .fn()
      .mockRejectedValue(new Error('Cubature overflow rejected by server'));

    // 1. Blank SKU without catalog blocks client-side without calling generateOrders
    useSimStore.setState({
      isOrderModalOpen: true,
      ordersConfig: null,
      generateOrders: mockGenerateOrders,
    });

    const { unmount } = render(<OrderGeneratorModal />);
    fireEvent.click(screen.getByTestId('manual-mode-exact'));

    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: /generate wave/i }));
    });

    expect(mockGenerateOrders).not.toHaveBeenCalled();
    expect(screen.getByTestId('modal-error-banner')).toHaveTextContent(
      /SKU item number is required/i,
    );
    unmount();

    // 2. Valid draft that fails on server displays error banner and preserves editor state
    useSimStore.setState({
      isOrderModalOpen: true,
      ordersConfig: createMockOrdersConfig(),
      generateOrders: mockGenerateOrders,
    });

    render(<OrderGeneratorModal />);
    fireEvent.click(screen.getByTestId('manual-mode-exact'));

    // Invalid zero cases blocks client-side even when SKU catalog is loaded
    fireEvent.change(screen.getByLabelText('Order 1 Line 1 Cases'), {
      target: { value: '0' },
    });
    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: /generate wave/i }));
    });
    expect(mockGenerateOrders).not.toHaveBeenCalled();
    expect(screen.getByTestId('modal-error-banner')).toHaveTextContent(
      /Cases needed must be an integer >= 1/i,
    );

    fireEvent.change(screen.getByLabelText('Order 1 Line 1 Cases'), {
      target: { value: '5' },
    });

    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: /generate wave/i }));
    });

    expect(mockGenerateOrders).toHaveBeenCalledTimes(1);
    expect(screen.getByTestId('modal-error-banner')).toHaveTextContent(
      /Cubature overflow rejected by server/i,
    );
    expect(screen.getByLabelText('Order 1 Line 1 SKU')).toBeInTheDocument();
  });

  it('test_automatic_waves_tab_integration: switches to Automatic Waves, saves live config, and supports direct auto tab opening', async () => {
    const updatedConfig = createMockOrdersConfig({
      auto_generate_pios: false,
      order_arrival_interval_s: 90,
    });
    const updateOrdersConfigSpy = vi.fn().mockResolvedValue(updatedConfig);

    useSimStore.setState({
      isOrderModalOpen: true,
      orderModalTab: 'manual',
      activeProfileId: 'default_warehouse',
      ordersConfig: createMockOrdersConfig({
        auto_generate_pios: true,
        order_arrival_interval_s: 120,
      }),
      updateOrdersConfig: updateOrdersConfigSpy,
    });

    const { unmount } = render(<OrderGeneratorModal />);

    // Status dot shows emerald when auto_generate_pios is true
    expect(screen.getByTestId('auto-waves-status-dot').className).toContain(
      'bg-emerald-400',
    );

    // Switch to Automatic Waves tab
    fireEvent.click(screen.getByTestId('tab-automatic-waves'));
    expect(screen.getByTestId('auto-config-live-status')).toBeInTheDocument();

    // Toggle auto_generate_pios off and change interval to 90s
    fireEvent.click(screen.getByTestId('auto-config-toggle'));
    fireEvent.change(screen.getByLabelText('Wave Interval (seconds)'), {
      target: { value: '90' },
    });

    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: /save auto-wave config/i }));
    });

    expect(updateOrdersConfigSpy).toHaveBeenCalledTimes(1);
    expect(updateOrdersConfigSpy).toHaveBeenCalledWith(
      expect.objectContaining({
        auto_generate_pios: false,
        order_arrival_interval_s: 90,
      }),
    );
    expect(screen.getByTestId('auto-config-success-banner')).toHaveTextContent(
      /Automatic wave configuration saved/i,
    );
    unmount();

    // Opening directly with orderModalTab: 'auto' lands straight on Automatic Waves tab
    useSimStore.setState({
      isOrderModalOpen: true,
      orderModalTab: 'auto',
      ordersConfig: createMockOrdersConfig({ auto_generate_pios: false }),
    });

    render(<OrderGeneratorModal />);
    expect(screen.getByTestId('auto-waves-status-dot').className).toContain(
      'bg-amber-400',
    );
    expect(screen.getByTestId('auto-config-live-status')).toBeInTheDocument();
  });

  it('test_manual_statistical_staggered_submission_preview_and_reset: previews lanes/slots, submits concurrency fields, and resets cleanly', async () => {
    const mockGenerateOrders = vi.fn().mockResolvedValue({
      generated_count: 6,
      pio_numbers: ['PIO-3001', 'PIO-3002', 'PIO-3003', 'PIO-3004', 'PIO-3005', 'PIO-3006'],
      snapshot: {} as WarehouseSnapshotPayload,
    });

    useSimStore.setState({
      isOrderModalOpen: true,
      ordersConfig: createMockOrdersConfig({
        picking_station_count: 2,
        fastest_picking_case_time_s: 8,
        picking_reserve_to_station_transit_s: 20,
      }),
      generateOrders: mockGenerateOrders,
    });

    render(<OrderGeneratorModal />);

    fireEvent.change(screen.getByLabelText('Order Count (PIOs)'), {
      target: { value: '6' },
    });

    const preview = screen.getByTestId('manual-schedule-preview');
    expect(preview).toHaveTextContent('Unlimited (parallel)');
    expect(preview).toHaveTextContent('1 slot');
    expect(screen.queryByTestId('input-max-concurrent-orders')).not.toBeInTheDocument();
    expect(screen.queryByTestId('concurrency-station-hint')).not.toBeInTheDocument();

    // Enable concurrency limit & configure 2 lanes with 30s stagger gap
    const toggle = screen.getByTestId('toggle-concurrency-limit') as HTMLInputElement;
    expect(toggle.checked).toBe(false);
    fireEvent.click(toggle);
    expect(toggle.checked).toBe(true);

    const maxConcurrentInput = screen.getByTestId(
      'input-max-concurrent-orders',
    ) as HTMLInputElement;
    const staggerGapInput = screen.getByTestId('input-stagger-gap-s') as HTMLInputElement;
    expect(maxConcurrentInput.value).toBe('2');

    fireEvent.change(maxConcurrentInput, { target: { value: '2' } });
    fireEvent.change(staggerGapInput, { target: { value: '30' } });

    // sim_time=120, lead=450 => start=570 (00:09:30); estDur=12*8+20=116; 3 slots + 2*30 => finish=978 (00:16:18), span=6m 48s
    expect(preview).toHaveTextContent('2 lanes');
    expect(preview).toHaveTextContent('3 slots');
    expect(preview).toHaveTextContent('00:09:30');
    expect(preview).toHaveTextContent('00:16:18');
    expect(preview).toHaveTextContent('6m 48s');
    expect(screen.queryByTestId('concurrency-station-hint')).not.toBeInTheDocument();

    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: /generate wave/i }));
    });

    expect(mockGenerateOrders).toHaveBeenCalledWith({
      count: 6,
      avg_items_needed: 4,
      simultaneous_items_picked: 2,
      avg_cases_per_item: 3,
      max_concurrent_orders: 2,
      stagger_gap_s: 30,
    });

    // Return via Generate More and reset to defaults
    fireEvent.click(screen.getByRole('button', { name: /generate more/i }));
    fireEvent.click(screen.getByRole('button', { name: /reset to defaults/i }));

    expect(
      (screen.getByTestId('toggle-concurrency-limit') as HTMLInputElement).checked,
    ).toBe(false);
    expect(screen.queryByTestId('input-max-concurrent-orders')).not.toBeInTheDocument();
    const resetPreview = screen.getByTestId('manual-schedule-preview');
    expect(resetPreview).toHaveTextContent('Unlimited (parallel)');
    expect(resetPreview).toHaveTextContent('1 slot');
  });

  it('test_manual_exact_staggered_submission_with_pinned_override_and_station_hint: handles pinned lead time, non-blocking station hint, and exact payload', async () => {
    const mockGenerateOrders = vi.fn().mockResolvedValue({
      generated_count: 3,
      pio_numbers: ['PIO-4001', 'PIO-4002', 'PIO-4003'],
      snapshot: {} as WarehouseSnapshotPayload,
    });

    const mockStations: StationCardState[] = [
      {
        station_id: 'pick-1',
        station_code: 'PICK-1',
        station_type: 'PICKING',
        operator_type: 'ROBOT',
        status: 'IDLE',
        progress_completed: 0,
        progress_total: 0,
        progress_pct: 0,
      },
      {
        station_id: 'pick-2',
        station_code: 'PICK-2',
        station_type: 'PICKING',
        operator_type: 'ROBOT',
        status: 'IDLE',
        progress_completed: 0,
        progress_total: 0,
        progress_pct: 0,
      },
    ];

    useSimStore.setState({
      isOrderModalOpen: true,
      snapshot: {
        sim_time: 100,
        picking_stations: mockStations,
      } as WarehouseSnapshotPayload,
      ordersConfig: createMockOrdersConfig({
        fastest_picking_case_time_s: 5,
        picking_reserve_to_station_transit_s: 10,
      }),
      generateOrders: mockGenerateOrders,
    });

    render(<OrderGeneratorModal />);
    fireEvent.click(screen.getByTestId('manual-mode-exact'));

    // Order #1 (unpinned): SKU-1001, 4 cases
    fireEvent.change(screen.getByLabelText('Order 1 Line 1 Cases'), {
      target: { value: '4' },
    });

    // Order #2 (pinned lead time 20s): SKU-2002, 2 cases
    fireEvent.click(screen.getByTestId('manual-exact-add-order'));
    fireEvent.change(screen.getByLabelText('Order 2 Line 1 SKU'), {
      target: { value: 'SKU-2002' },
    });
    fireEvent.change(screen.getByLabelText('Order 2 Line 1 Cases'), {
      target: { value: '2' },
    });
    fireEvent.click(screen.getByTestId('manual-exact-order-1-overrides-toggle'));
    fireEvent.change(screen.getByLabelText('Order 2 Lead Time (s)'), {
      target: { value: '20' },
    });

    // Order #3 (unpinned): SKU-1001, 6 cases
    fireEvent.click(screen.getByTestId('manual-exact-add-order'));
    fireEvent.change(screen.getByLabelText('Order 3 Line 1 Cases'), {
      target: { value: '6' },
    });

    // Enable concurrency limit and exceed 2 physical picking stations
    fireEvent.click(screen.getByTestId('toggle-concurrency-limit'));
    const maxConcurrentInput = screen.getByTestId(
      'input-max-concurrent-orders',
    ) as HTMLInputElement;
    expect(maxConcurrentInput.value).toBe('2');

    fireEvent.change(maxConcurrentInput, { target: { value: '4' } });
    fireEvent.change(screen.getByTestId('input-stagger-gap-s'), {
      target: { value: '10' },
    });

    const stationHint = screen.getByTestId('concurrency-station-hint');
    expect(stationHint).toBeInTheDocument();
    expect(stationHint).toHaveTextContent('4');
    expect(stationHint).toHaveTextContent('2');

    const submitBtn = screen.getByRole('button', { name: /generate wave/i });
    expect(submitBtn).not.toBeDisabled();

    const preview = screen.getByTestId('manual-schedule-preview');
    expect(preview).toHaveTextContent('4 lanes');
    expect(preview).toHaveTextContent(/1 pinned order keeps explicit lead time outside/i);
    expect(preview).toHaveTextContent('00:02:00');
    expect(preview).toHaveTextContent('00:09:50');

    await act(async () => {
      fireEvent.click(submitBtn);
    });

    expect(mockGenerateOrders).toHaveBeenCalledWith({
      mode: 'exact',
      exact_orders: [
        { lines: [{ item_number: 'SKU-1001', cases_needed: 4 }] },
        {
          lines: [{ item_number: 'SKU-2002', cases_needed: 2 }],
          planned_start_lead_time_s: 20,
        },
        { lines: [{ item_number: 'SKU-1001', cases_needed: 6 }] },
      ],
      max_concurrent_orders: 4,
      stagger_gap_s: 10,
    });
  });

  it('test_manual_concurrency_client_side_validation_and_auto_tab_isolation: validates concurrency inputs, handles missing timing fallback, and isolates Automatic Waves tab', async () => {
    const mockGenerateOrders = vi.fn();

    useSimStore.setState({
      isOrderModalOpen: true,
      ordersConfig: createMockOrdersConfig(),
      generateOrders: mockGenerateOrders,
    });

    render(<OrderGeneratorModal />);

    // Graceful fallback when timing metadata is absent
    expect(screen.getByTestId('manual-schedule-preview')).toHaveTextContent(
      /Starts at 00:09:30 \(span unavailable until config timing loads\)/i,
    );

    fireEvent.click(screen.getByTestId('toggle-concurrency-limit'));

    // Invalid max_concurrent_orders: 0
    fireEvent.change(screen.getByTestId('input-max-concurrent-orders'), {
      target: { value: '0' },
    });
    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: /generate wave/i }));
    });
    expect(mockGenerateOrders).not.toHaveBeenCalled();
    expect(screen.getByTestId('modal-error-banner')).toHaveTextContent(
      /Max concurrent orders must be an integer >= 1/i,
    );

    // Invalid max_concurrent_orders: fractional 1.5
    fireEvent.change(screen.getByTestId('input-max-concurrent-orders'), {
      target: { value: '1.5' },
    });
    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: /generate wave/i }));
    });
    expect(mockGenerateOrders).not.toHaveBeenCalled();
    expect(screen.getByTestId('modal-error-banner')).toHaveTextContent(
      /Max concurrent orders must be an integer >= 1/i,
    );

    // Valid max_concurrent_orders (2), negative stagger_gap_s (-5)
    fireEvent.change(screen.getByTestId('input-max-concurrent-orders'), {
      target: { value: '2' },
    });
    fireEvent.change(screen.getByTestId('input-stagger-gap-s'), {
      target: { value: '-5' },
    });
    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: /generate wave/i }));
    });
    expect(mockGenerateOrders).not.toHaveBeenCalled();
    expect(screen.getByTestId('modal-error-banner')).toHaveTextContent(
      /Stagger gap must be >= 0 seconds/i,
    );

    // Automatic Waves tab isolation
    fireEvent.click(screen.getByTestId('tab-automatic-waves'));
    expect(screen.getByTestId('auto-config-live-status')).toBeInTheDocument();
    expect(screen.queryByTestId('toggle-concurrency-limit')).not.toBeInTheDocument();
    expect(screen.queryByTestId('manual-concurrency-section')).not.toBeInTheDocument();
    expect(screen.queryByTestId('manual-schedule-preview')).not.toBeInTheDocument();
  });
});
