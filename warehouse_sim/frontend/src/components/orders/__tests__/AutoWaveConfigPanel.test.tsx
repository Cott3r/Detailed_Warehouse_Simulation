import { describe, it, expect, vi, beforeEach } from 'vitest';
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { AutoWaveConfigPanel } from '../AutoWaveConfigPanel';
import type { PIOConfigResponse, UpdatePIOConfigRequest } from '../../../types/warehouse';

function createMockOrdersConfig(
  overrides: Partial<PIOConfigResponse> = {},
): PIOConfigResponse {
  return {
    profile_id: 'default_warehouse',
    state_id: 'state-123',
    sim_time: 120,
    auto_generate_pios: true,
    auto_mode: 'statistical',
    auto_wave_batch_size: null,
    order_arrival_interval_s: 120,
    strategy_name: 'statistical_multi_sku',
    avg_items_needed_per_order: 4,
    sku_count_distribution: 'POISSON',
    avg_cases_per_item: 3,
    cases_per_item_distribution: 'POISSON',
    simultaneous_items_picked: 2,
    planned_start_lead_time_s: 600,
    staging_slack_time_s: 1800,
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
      loading_aid_code: 'EUR',
      max_load_volume_m3: 1.44,
      max_weight_kg: 800,
    },
    available_items: [
      {
        item_number: 'SKU-1001',
        name: 'Sparkling Water 12pk',
        abc_class: 'A',
        weight_kg_per_case: 10,
        default_pkv_code: 'PKV-1001',
        cases_per_layer: 12,
        layers_per_pallet: 4,
        case_volume_m3: 0.02,
      },
      {
        item_number: 'SKU-2002',
        name: 'Organic Oat Milk 6pk',
        abc_class: 'B',
        weight_kg_per_case: 8,
        default_pkv_code: 'PKV-2002',
        cases_per_layer: 10,
        layers_per_pallet: 5,
        case_volume_m3: 0.018,
      },
    ],
    snapshot: null,
    ...overrides,
  };
}

describe('AutoWaveConfigPanel', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it('displays loading spinner when ordersConfig is null and isLoading is true', () => {
    const onSave = vi.fn();

    render(
      <AutoWaveConfigPanel
        ordersConfig={null}
        isLoading={true}
        isSaving={false}
        onSave={onSave}
      />,
    );

    expect(screen.getByTestId('auto-config-loading')).toBeInTheDocument();
    expect(
      screen.getByText('Loading automatic wave configuration...'),
    ).toBeInTheDocument();
  });

  it('displays empty state with retry action when ordersConfig is unavailable', () => {
    const onSave = vi.fn();
    const onRefresh = vi.fn();

    render(
      <AutoWaveConfigPanel
        ordersConfig={null}
        isLoading={false}
        isSaving={false}
        onSave={onSave}
        onRefresh={onRefresh}
      />,
    );

    expect(screen.getByTestId('auto-config-empty')).toBeInTheDocument();
    const retryBtn = screen.getByRole('button', { name: /retry/i });
    fireEvent.click(retryBtn);
    expect(onRefresh).toHaveBeenCalledTimes(1);
  });

  it('edits statistical auto-wave settings including nullable auto_wave_batch_size and saves payload', async () => {
    const config = createMockOrdersConfig();
    const onSave = vi.fn(
      async (req: UpdatePIOConfigRequest): Promise<PIOConfigResponse> => ({
        ...config,
        ...req,
        auto_wave_batch_size:
          req.auto_wave_batch_size === undefined
            ? config.auto_wave_batch_size
            : req.auto_wave_batch_size,
      }),
    );

    render(
      <AutoWaveConfigPanel
        ordersConfig={config}
        isLoading={false}
        isSaving={false}
        onSave={onSave}
      />,
    );

    const statusBar = screen.getByTestId('auto-config-live-status');
    expect(statusBar).toHaveTextContent('Auto-Gen: ON');
    expect(statusBar).toHaveTextContent('Mode: statistical');
    expect(statusBar).toHaveTextContent('Interval: 120s');
    expect(statusBar).toHaveTextContent('Next Wave: 00:04:00');

    // Toggle auto_generate_pios OFF
    const toggle = screen.getByTestId('auto-config-toggle') as HTMLInputElement;
    expect(toggle.checked).toBe(true);
    fireEvent.click(toggle);
    expect(toggle.checked).toBe(false);

    // Click 30s preset, then type explicit 45
    fireEvent.click(screen.getByRole('button', { name: '30s' }));
    const intervalInput = screen.getByLabelText(
      'Wave Interval (seconds)',
    ) as HTMLInputElement;
    expect(intervalInput.value).toBe('30');
    fireEvent.change(intervalInput, { target: { value: '45' } });
    expect(intervalInput.value).toBe('45');

    // Enable fixed batch size and set to 6
    const fixedBatchCheckbox = screen.getByLabelText(
      'Fixed Wave Batch Size',
    ) as HTMLInputElement;
    expect(fixedBatchCheckbox.checked).toBe(false);
    fireEvent.click(fixedBatchCheckbox);
    const batchSizeInput = screen.getByLabelText(
      'Auto Wave Batch Size',
    ) as HTMLInputElement;
    expect(batchSizeInput).not.toBeDisabled();
    fireEvent.change(batchSizeInput, { target: { value: '6' } });

    // Update strategy, distributions, and numeric statistical parameters
    fireEvent.change(screen.getByLabelText('Generation Strategy'), {
      target: { value: 'abc_velocity_weighted' },
    });
    fireEvent.change(screen.getByLabelText('Avg SKUs per Order'), {
      target: { value: '5.5' },
    });
    fireEvent.change(screen.getByLabelText('SKU Count Distribution'), {
      target: { value: 'FIXED' },
    });
    fireEvent.change(screen.getByLabelText('Avg Cases per SKU'), {
      target: { value: '2.5' },
    });
    fireEvent.change(screen.getByLabelText('Cases Distribution'), {
      target: { value: 'UNIFORM' },
    });
    fireEvent.change(screen.getByLabelText('Simultaneous Items Picked'), {
      target: { value: '4' },
    });
    fireEvent.change(screen.getByLabelText('Planned Start Lead Time (s)'), {
      target: { value: '900' },
    });
    fireEvent.change(screen.getByLabelText('Staging Slack Time (s)'), {
      target: { value: '2400' },
    });

    fireEvent.click(screen.getByRole('button', { name: /save auto-wave config/i }));

    await waitFor(() => {
      expect(onSave).toHaveBeenCalledTimes(1);
    });

    expect(onSave).toHaveBeenNthCalledWith(1, {
      auto_generate_pios: false,
      order_arrival_interval_s: 45,
      reschedule_pending_wave: true,
      auto_mode: 'statistical',
      strategy_name: 'abc_velocity_weighted',
      auto_wave_batch_size: 6,
      avg_items_needed_per_order: 5.5,
      sku_count_distribution: 'FIXED',
      avg_cases_per_item: 2.5,
      cases_per_item_distribution: 'UNIFORM',
      simultaneous_items_picked: 4,
      planned_start_lead_time_s: 900,
      staging_slack_time_s: 2400,
    });

    expect(screen.getByTestId('auto-config-success-banner')).toHaveTextContent(
      'Automatic wave configuration saved',
    );

    // Clear fixed batch size back to null (Auto) and save again
    fireEvent.click(screen.getByLabelText('Fixed Wave Batch Size'));
    expect(screen.getByLabelText('Auto Wave Batch Size')).toBeDisabled();

    fireEvent.click(screen.getByRole('button', { name: /save auto-wave config/i }));

    await waitFor(() => {
      expect(onSave).toHaveBeenCalledTimes(2);
    });
    expect(onSave.mock.calls[1][0].auto_wave_batch_size).toBeNull();
  });

  it('supports exact_repeat editing and blocks saving empty exact orders when auto_generate_pios is ON', async () => {
    const config = createMockOrdersConfig({ auto_generate_pios: true });
    const onSave = vi.fn(
      async (req: UpdatePIOConfigRequest): Promise<PIOConfigResponse> => ({
        ...config,
        ...req,
      }),
    );

    render(
      <AutoWaveConfigPanel
        ordersConfig={config}
        isLoading={false}
        isSaving={false}
        onSave={onSave}
      />,
    );

    // Switch to Exact Repeat (auto-seeds 1 order from available_items)
    fireEvent.click(screen.getByTestId('auto-mode-exact_repeat'));
    const editor = screen.getByTestId('repeat-exact');
    expect(editor).toBeInTheDocument();

    // Edit SKU and cases on Order 1 Line 1
    fireEvent.change(within(editor).getByLabelText('Order 1 Line 1 SKU'), {
      target: { value: 'SKU-2002' },
    });
    fireEvent.change(within(editor).getByLabelText('Order 1 Line 1 Cases'), {
      target: { value: '12' },
    });

    fireEvent.click(screen.getByRole('button', { name: /save auto-wave config/i }));

    await waitFor(() => {
      expect(onSave).toHaveBeenCalledTimes(1);
    });

    expect(onSave.mock.calls[0][0]).toEqual(
      expect.objectContaining({
        auto_generate_pios: true,
        auto_mode: 'exact_repeat',
        exact_orders: [
          {
            lines: [{ item_number: 'SKU-2002', cases_needed: 12 }],
          },
        ],
      }),
    );

    // Remove all orders while auto_generate_pios is ON -> blocked by validation
    fireEvent.click(within(editor).getByRole('button', { name: 'Remove order 1' }));
    expect(within(editor).queryByTestId('repeat-exact-order-0')).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: /save auto-wave config/i }));

    expect(onSave).toHaveBeenCalledTimes(1);
    const errorBanner = screen.getByTestId('auto-config-error-banner');
    expect(errorBanner).toBeInTheDocument();
    expect(errorBanner).toHaveTextContent(
      'At least one exact picking order is required.',
    );
  });

  it('supports exact_queue wave creation, reordering, duplication, exhaustion behavior, and cursor reset', async () => {
    const config = createMockOrdersConfig({ auto_generate_pios: true });
    const onSave = vi.fn(
      async (req: UpdatePIOConfigRequest): Promise<PIOConfigResponse> => ({
        ...config,
        ...req,
      }),
    );

    render(
      <AutoWaveConfigPanel
        ordersConfig={config}
        isLoading={false}
        isSaving={false}
        onSave={onSave}
      />,
    );

    // Switch to Exact Queue -> auto-seeds Wave #1
    fireEvent.click(screen.getByTestId('auto-mode-exact_queue'));
    expect(screen.getByTestId('queue-wave-card-0')).toBeInTheDocument();

    // Set Wave #1 Order 1 Cases = 4
    fireEvent.change(
      within(screen.getByTestId('queue-wave-card-0')).getByLabelText(
        'Order 1 Line 1 Cases',
      ),
      { target: { value: '4' } },
    );

    // Add 2nd wave and set SKU-2002, Cases = 9
    fireEvent.click(screen.getByTestId('add-queue-wave-btn'));
    const wave2Card = screen.getByTestId('queue-wave-card-1');
    fireEvent.change(within(wave2Card).getByLabelText('Order 1 Line 1 SKU'), {
      target: { value: 'SKU-2002' },
    });
    fireEvent.change(within(wave2Card).getByLabelText('Order 1 Line 1 Cases'), {
      target: { value: '9' },
    });

    // Move Wave 2 up so it becomes Wave 1
    fireEvent.click(screen.getByRole('button', { name: 'Move wave 2 up' }));

    // Select fallback_statistical & check cursor reset
    fireEvent.change(screen.getByLabelText('Queue Exhausted Behavior'), {
      target: { value: 'fallback_statistical' },
    });
    fireEvent.click(
      screen.getByLabelText('Reset wave queue cursor to Wave 1 on save'),
    );

    fireEvent.click(screen.getByRole('button', { name: /save auto-wave config/i }));

    await waitFor(() => {
      expect(onSave).toHaveBeenCalledTimes(1);
    });

    expect(onSave.mock.calls[0][0]).toEqual(
      expect.objectContaining({
        auto_mode: 'exact_queue',
        queue_exhausted_behavior: 'fallback_statistical',
        reset_exact_wave_cursor: true,
        exact_wave_queue: [
          [{ lines: [{ item_number: 'SKU-2002', cases_needed: 9 }] }],
          [{ lines: [{ item_number: 'SKU-1001', cases_needed: 4 }] }],
        ],
      }),
    );

    // Duplicate Wave 1, Move Wave 1 Down, and Remove waves to exercise queue actions
    fireEvent.click(screen.getByRole('button', { name: 'Duplicate wave 1' }));
    expect(screen.getByTestId('queue-wave-card-2')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Move wave 1 down' }));
    fireEvent.click(screen.getByRole('button', { name: 'Remove wave 3' }));
    expect(screen.queryByTestId('queue-wave-card-2')).not.toBeInTheDocument();
  });

  it('validates empty exact_wave_queue and non-positive wave intervals client-side before calling onSave', () => {
    const config = createMockOrdersConfig({ auto_generate_pios: true });
    const onSave = vi.fn();

    render(
      <AutoWaveConfigPanel
        ordersConfig={config}
        isLoading={false}
        isSaving={false}
        onSave={onSave}
      />,
    );

    // Invalid interval (0s) triggers client validation banner cleanly
    fireEvent.change(screen.getByLabelText('Wave Interval (seconds)'), {
      target: { value: '0' },
    });
    fireEvent.click(screen.getByRole('button', { name: /save auto-wave config/i }));
    expect(onSave).not.toHaveBeenCalled();
    expect(screen.getByTestId('auto-config-error-banner')).toHaveTextContent(
      'Wave arrival interval must be greater than 0 seconds.',
    );

    // Restore valid interval, switch to Exact Queue, remove the seeded wave -> blocked
    fireEvent.change(screen.getByLabelText('Wave Interval (seconds)'), {
      target: { value: '60' },
    });
    fireEvent.click(screen.getByTestId('auto-mode-exact_queue'));
    fireEvent.click(screen.getByRole('button', { name: 'Remove wave 1' }));
    fireEvent.click(screen.getByRole('button', { name: /save auto-wave config/i }));

    expect(onSave).not.toHaveBeenCalled();
    expect(screen.getByTestId('auto-config-error-banner')).toHaveTextContent(
      'Exact Wave Queue mode requires at least one wave when automatic generation is enabled.',
    );
  });

  it('renders accurate wave cursor status badges (Completed, Next Wave, Queued) when cursor === 1 on a 3-wave queue', () => {
    const config = createMockOrdersConfig({
      auto_mode: 'exact_queue',
      exact_wave_cursor: 1,
      remaining_exact_waves: 2,
      exact_wave_queue: [
        [{ lines: [{ item_number: 'SKU-1001', cases_needed: 2 }] }],
        [{ lines: [{ item_number: 'SKU-2002', cases_needed: 3 }] }],
        [{ lines: [{ item_number: 'SKU-1001', cases_needed: 5 }] }],
      ],
    });

    render(
      <AutoWaveConfigPanel
        ordersConfig={config}
        isLoading={false}
        isSaving={false}
        onSave={vi.fn()}
      />,
    );

    expect(screen.getByTestId('auto-config-live-status')).toHaveTextContent(
      'Queue Cursor: 1 / 3 (2 remaining)',
    );
    expect(screen.getByTestId('queue-wave-0-status')).toHaveTextContent('Completed');
    expect(screen.getByTestId('queue-wave-1-status')).toHaveTextContent('Next Wave');
    expect(screen.getByTestId('queue-wave-2-status')).toHaveTextContent('Queued');
  });

  it('displays API error banner cleanly when onSave rejects and supports Discard Changes & Close', async () => {
    const config = createMockOrdersConfig();
    const onSave = vi.fn().mockRejectedValue(new Error('Unknown PIO strategy'));
    const onCancel = vi.fn();

    render(
      <AutoWaveConfigPanel
        ordersConfig={config}
        isLoading={false}
        isSaving={false}
        onSave={onSave}
        onCancel={onCancel}
      />,
    );

    const intervalInput = screen.getByLabelText(
      'Wave Interval (seconds)',
    ) as HTMLInputElement;
    fireEvent.change(intervalInput, { target: { value: '90' } });
    fireEvent.click(screen.getByRole('button', { name: /save auto-wave config/i }));

    await waitFor(() => {
      expect(screen.getByTestId('auto-config-error-banner')).toHaveTextContent(
        'Unknown PIO strategy',
      );
    });
    expect(screen.queryByTestId('auto-config-success-banner')).not.toBeInTheDocument();

    // Discard Changes restores live config values and clears error banner
    fireEvent.click(screen.getByRole('button', { name: /discard changes/i }));
    expect(intervalInput.value).toBe('120');
    expect(screen.queryByTestId('auto-config-error-banner')).not.toBeInTheDocument();

    // Close button invokes onCancel
    fireEvent.click(screen.getByRole('button', { name: /^close$/i }));
    expect(onCancel).toHaveBeenCalledTimes(1);
  });
});
