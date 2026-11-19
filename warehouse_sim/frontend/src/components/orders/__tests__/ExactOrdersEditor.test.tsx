import React, { useState } from 'react';
import { describe, it, expect, vi } from 'vitest';
import { render, screen, fireEvent } from '@testing-library/react';
import { ExactOrdersEditor } from '../ExactOrdersEditor';
import type {
  AvailableCatalogItem,
  ExactOrderSpec,
  TargetCubatureSummary,
} from '../../../types/warehouse';

const mockItems: AvailableCatalogItem[] = [
  {
    item_number: 'SKU-1001',
    name: 'Pallet Widget A',
    abc_class: 'A',
    weight_kg_per_case: 10,
    default_pkv_code: 'PKV-10',
    cases_per_layer: 8,
    layers_per_pallet: 5,
    case_volume_m3: 0.05,
  },
  {
    item_number: 'SKU-2002',
    name: 'Heavy Gear B',
    abc_class: 'B',
    weight_kg_per_case: 50,
    default_pkv_code: 'PKV-20',
    cases_per_layer: 4,
    layers_per_pallet: 4,
    case_volume_m3: 0.02,
  },
];

const mockCubature: TargetCubatureSummary = {
  name: 'CUB-EURO-PALLET-STD',
  loading_aid_code: 'EURO',
  max_load_volume_m3: 1.75,
  max_weight_kg: 1000,
};

interface WrapperProps {
  initialOrders: ExactOrderSpec[];
  availableItems?: AvailableCatalogItem[];
  targetCubature?: TargetCubatureSummary | null;
  minOrders?: number;
  addOrderLabel?: string;
  onOrdersSnapshot?: (orders: ExactOrderSpec[]) => void;
}

const StatefulEditorWrapper: React.FC<WrapperProps> = ({
  initialOrders,
  availableItems = mockItems,
  targetCubature = mockCubature,
  minOrders = 1,
  addOrderLabel,
  onOrdersSnapshot,
}) => {
  const [orders, setOrders] = useState<ExactOrderSpec[]>(initialOrders);

  const handleChange = (nextOrders: ExactOrderSpec[]) => {
    setOrders(nextOrders);
    onOrdersSnapshot?.(nextOrders);
  };

  return (
    <div>
      <ExactOrdersEditor
        orders={orders}
        onChange={handleChange}
        availableItems={availableItems}
        targetCubature={targetCubature}
        minOrders={minOrders}
        addOrderLabel={addOrderLabel}
      />
      <pre data-testid="orders-json">{JSON.stringify(orders)}</pre>
    </div>
  );
};

function readOrdersJson(): ExactOrderSpec[] {
  return JSON.parse(screen.getByTestId('orders-json').textContent || '[]');
}

describe('ExactOrdersEditor component', () => {
  it('renders initial order with catalog select options and cases input', () => {
    render(
      <StatefulEditorWrapper
        initialOrders={[{ lines: [{ item_number: 'SKU-1001', cases_needed: 4 }] }]}
      />,
    );

    expect(screen.getByText('Order #1')).toBeInTheDocument();
    const skuSelect = screen.getByLabelText(
      'Order 1 Line 1 SKU',
    ) as HTMLSelectElement;
    expect(skuSelect.tagName).toBe('SELECT');
    expect(skuSelect.value).toBe('SKU-1001');
    expect(screen.getByRole('option', { name: /SKU-1001 — Pallet Widget A/i })).toBeInTheDocument();
    expect(screen.getByRole('option', { name: /SKU-2002 — Heavy Gear B/i })).toBeInTheDocument();

    const casesInput = screen.getByLabelText(
      'Order 1 Line 1 Cases',
    ) as HTMLInputElement;
    expect(casesInput.value).toBe('4');
    expect(screen.getByTestId('exact-editor-order-0-cubature').textContent).toContain(
      'Vol: 0.20/1.75 m³ · Wt: 40.0/1000.0 kg',
    );
  });

  it('adds, updates, and removes SKU lines while protecting the last remaining line', () => {
    render(
      <StatefulEditorWrapper
        initialOrders={[{ lines: [{ item_number: 'SKU-1001', cases_needed: 2 }] }]}
      />,
    );

    // Last line delete button is disabled initially
    const removeLine1Btn = screen.getByLabelText('Remove line 1 from order 1');
    expect(removeLine1Btn).toBeDisabled();

    // Add second line
    fireEvent.click(screen.getByRole('button', { name: /Add SKU Line/i }));
    expect(removeLine1Btn).not.toBeDisabled();

    const skuSelect2 = screen.getByLabelText(
      'Order 1 Line 2 SKU',
    ) as HTMLSelectElement;
    const casesInput2 = screen.getByLabelText(
      'Order 1 Line 2 Cases',
    ) as HTMLInputElement;

    fireEvent.change(skuSelect2, { target: { value: 'SKU-2002' } });
    fireEvent.change(casesInput2, { target: { value: '5' } });

    expect(readOrdersJson()).toEqual([
      {
        lines: [
          { item_number: 'SKU-1001', cases_needed: 2 },
          { item_number: 'SKU-2002', cases_needed: 5 },
        ],
      },
    ]);

    // Clearing cases input avoids NaN and stores 0 safely
    fireEvent.change(casesInput2, { target: { value: '' } });
    expect(readOrdersJson()[0].lines[1].cases_needed).toBe(0);
    expect(casesInput2.value).toBe('');

    // Remove line 1, keeping line 2 (now line 1) protected
    fireEvent.click(screen.getByLabelText('Remove line 1 from order 1'));
    expect(readOrdersJson()).toEqual([
      { lines: [{ item_number: 'SKU-2002', cases_needed: 0 }] },
    ]);
    expect(screen.getByLabelText('Remove line 1 from order 1')).toBeDisabled();
  });

  it('adds and duplicates orders cleanly without mutating the original spec', () => {
    const initialSnapshot: ExactOrderSpec[] = [
      {
        lines: [{ item_number: 'SKU-1001', cases_needed: 3 }],
        simultaneous_items_picked: 2,
      },
    ];
    const frozenOriginalCopy = structuredClone(initialSnapshot);
    const spy = vi.fn();

    render(
      <StatefulEditorWrapper
        initialOrders={initialSnapshot}
        onOrdersSnapshot={spy}
      />,
    );

    // Duplicate Order #1 -> inserts independent clone at Order #2
    fireEvent.click(screen.getByLabelText('Duplicate order 1'));
    expect(screen.getByText('Order #2')).toBeInTheDocument();

    // Mutate duplicated Order #2 cases and overrides
    fireEvent.change(screen.getByLabelText('Order 2 Line 1 Cases'), {
      target: { value: '12' },
    });
    fireEvent.change(screen.getByLabelText('Order 2 Simultaneous Items'), {
      target: { value: '5' },
    });

    const latestOrders = readOrdersJson();
    expect(latestOrders).toHaveLength(2);
    expect(latestOrders[0]).toEqual({
      lines: [{ item_number: 'SKU-1001', cases_needed: 3 }],
      simultaneous_items_picked: 2,
    });
    expect(latestOrders[1]).toEqual({
      lines: [{ item_number: 'SKU-1001', cases_needed: 12 }],
      simultaneous_items_picked: 5,
    });

    // Original initialSnapshot passed by parent was never mutated in place
    expect(initialSnapshot).toEqual(frozenOriginalCopy);

    // Add a fresh order via Add Order button
    fireEvent.click(screen.getByTestId('exact-editor-add-order'));
    expect(screen.getByText('Order #3')).toBeInTheDocument();
    expect(readOrdersJson()).toHaveLength(3);

    // Remove Order #2
    fireEvent.click(screen.getByLabelText('Remove order 2'));
    expect(readOrdersJson()).toHaveLength(2);
  });

  it('displays amber cubature split estimate when volume or weight exceeds single pallet capacity', () => {
    render(
      <StatefulEditorWrapper
        initialOrders={[{ lines: [{ item_number: 'SKU-1001', cases_needed: 10 }] }]}
      />,
    );

    expect(
      screen.queryByTestId('exact-editor-order-0-overflow-warning'),
    ).not.toBeInTheDocument();

    // 40 * 0.05 m³ = 2.00 m³ > 1.75 m³ => 2 pallets est.
    fireEvent.change(screen.getByLabelText('Order 1 Line 1 Cases'), {
      target: { value: '40' },
    });

    const warning = screen.getByTestId('exact-editor-order-0-overflow-warning');
    expect(warning).toHaveTextContent(/Exceeds single pallet/i);
    expect(warning).toHaveTextContent(/2 pallets est\./i);

    // Switch to heavy SKU-2002: 21 * 50kg = 1050kg > 1000kg (volume 0.42 <= 1.75) => still warns
    fireEvent.change(screen.getByLabelText('Order 1 Line 1 SKU'), {
      target: { value: 'SKU-2002' },
    });
    fireEvent.change(screen.getByLabelText('Order 1 Line 1 Cases'), {
      target: { value: '21' },
    });

    const weightWarning = screen.getByTestId('exact-editor-order-0-overflow-warning');
    expect(weightWarning).toHaveTextContent(/2 pallets est\./i);
  });

  it('expands, edits, and clears optional per-order overrides back to undefined', () => {
    render(
      <StatefulEditorWrapper
        initialOrders={[{ lines: [{ item_number: 'SKU-1001', cases_needed: 2 }] }]}
      />,
    );

    const toggleBtn = screen.getByTestId('exact-editor-order-0-overrides-toggle');
    expect(toggleBtn).toHaveAttribute('aria-expanded', 'false');
    expect(
      screen.queryByLabelText('Order 1 Simultaneous Items'),
    ).not.toBeInTheDocument();

    // Expand overrides
    fireEvent.click(toggleBtn);
    expect(toggleBtn).toHaveAttribute('aria-expanded', 'true');

    const simInput = screen.getByLabelText(
      'Order 1 Simultaneous Items',
    ) as HTMLInputElement;
    const leadInput = screen.getByLabelText(
      'Order 1 Lead Time (s)',
    ) as HTMLInputElement;
    const slackInput = screen.getByLabelText(
      'Order 1 Slack Time (s)',
    ) as HTMLInputElement;

    fireEvent.change(simInput, { target: { value: '3' } });
    fireEvent.change(leadInput, { target: { value: '0' } });
    fireEvent.change(slackInput, { target: { value: '900' } });

    expect(readOrdersJson()[0]).toEqual({
      lines: [{ item_number: 'SKU-1001', cases_needed: 2 }],
      simultaneous_items_picked: 3,
      planned_start_lead_time_s: 0,
      staging_slack_time_s: 900,
    });

    // Clear all overrides -> reset to undefined (omitted from JSON)
    fireEvent.change(simInput, { target: { value: '' } });
    fireEvent.change(leadInput, { target: { value: '' } });
    fireEvent.change(slackInput, { target: { value: '' } });

    const clearedOrder = readOrdersJson()[0];
    expect(clearedOrder.simultaneous_items_picked).toBeUndefined();
    expect(clearedOrder.planned_start_lead_time_s).toBeUndefined();
    expect(clearedOrder.staging_slack_time_s).toBeUndefined();
    expect(clearedOrder).toEqual({
      lines: [{ item_number: 'SKU-1001', cases_needed: 2 }],
    });
  });

  it('renders text input fallback when availableItems is empty and preserves unlisted SKUs when catalog is populated', () => {
    const { rerender } = render(
      <StatefulEditorWrapper
        initialOrders={[{ lines: [{ item_number: '', cases_needed: 1 }] }]}
        availableItems={[]}
        targetCubature={null}
      />,
    );

    const textInput = screen.getByLabelText('Order 1 Line 1 SKU') as HTMLInputElement;
    expect(textInput.tagName).toBe('INPUT');
    expect(textInput.type).toBe('text');

    fireEvent.change(textInput, { target: { value: 'MANUAL-SKU-99' } });
    expect(readOrdersJson()[0].lines[0].item_number).toBe('MANUAL-SKU-99');

    // Rerender with populated catalog while unlisted SKU is selected -> fallback option preserved
    rerender(
      <StatefulEditorWrapper
        key="populated-catalog"
        initialOrders={[{ lines: [{ item_number: 'MANUAL-SKU-99', cases_needed: 2 }] }]}
        availableItems={mockItems}
        targetCubature={mockCubature}
      />,
    );
    const selectAfter = screen.getByLabelText('Order 1 Line 1 SKU') as HTMLSelectElement;
    expect(selectAfter.tagName).toBe('SELECT');
    expect(selectAfter.value).toBe('MANUAL-SKU-99');
    expect(screen.getByText(/Unlisted SKU\(s\) not in profile catalog: MANUAL-SKU-99/i)).toBeInTheDocument();
  });

  it('supports empty orders state when minOrders is 0', () => {
    render(
      <StatefulEditorWrapper
        initialOrders={[]}
        minOrders={0}
        addOrderLabel="Add Wave Order"
      />,
    );

    expect(screen.getByText(/No exact picking orders defined yet/i)).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /Add Wave Order/i }));
    expect(screen.getByText('Order #1')).toBeInTheDocument();
    expect(screen.getByLabelText('Remove order 1')).not.toBeDisabled();
  });
});
