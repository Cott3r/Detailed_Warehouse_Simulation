import { describe, it, expect, beforeEach, vi } from 'vitest';
import { render, screen, fireEvent, act } from '@testing-library/react';
import { OrderGeneratorModal } from '../OrderGeneratorModal';
import { useSimStore } from '../../store/useSimStore';
import type { WarehouseSnapshotPayload } from '../../types/warehouse';

describe('OrderGeneratorModal Component', () => {
  beforeEach(() => {
    useSimStore.setState({
      isOrderModalOpen: false,
      setOrderModalOpen: vi.fn(),
      generateOrders: vi.fn(),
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
});
