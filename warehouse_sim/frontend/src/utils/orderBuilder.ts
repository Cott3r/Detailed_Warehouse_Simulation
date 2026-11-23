import type {
  AutoGenerationMode,
  AvailableCatalogItem,
  CasesPerItemDistribution,
  ExactOrderLineSpec,
  ExactOrderSpec,
  QueueExhaustedBehavior,
  SKUCountDistribution,
  TargetCubatureSummary,
} from '../types/warehouse';

export interface ExactOrderCubatureEstimate {
  totalCases: number;
  totalVolumeM3: number;
  totalWeightKg: number;
  unknownSkus: string[];
  exceedsVolume: boolean;
  exceedsWeight: boolean;
  estimatedPallets: number;
  hasCatalogMatch: boolean;
}

export interface ExactOrderCatalogOptions {
  knownCatalogItems?: Record<string, AvailableCatalogItem>;
  catalogIsTruncated?: boolean;
  labelPrefix?: string;
}

export interface AutoWaveDraftLike {
  auto_generate_pios: boolean;
  auto_mode: AutoGenerationMode;
  auto_wave_batch_size: number | null;
  order_arrival_interval_s: number;
  strategy_name?: string;
  avg_items_needed_per_order: number;
  sku_count_distribution?: SKUCountDistribution;
  avg_cases_per_item: number;
  cases_per_item_distribution?: CasesPerItemDistribution;
  simultaneous_items_picked: number;
  planned_start_lead_time_s: number;
  staging_slack_time_s: number;
  exact_orders: ExactOrderSpec[];
  exact_wave_queue: ExactOrderSpec[][];
  queue_exhausted_behavior?: QueueExhaustedBehavior;
}

const CUBATURE_EPSILON = 1e-9;

export function createEmptyOrderLine(
  availableItems: AvailableCatalogItem[],
): ExactOrderLineSpec {
  return {
    item_number: availableItems[0]?.item_number ?? '',
    cases_needed: 1,
  };
}

export function createEmptyExactOrder(
  availableItems: AvailableCatalogItem[],
): ExactOrderSpec {
  return {
    lines: [createEmptyOrderLine(availableItems)],
  };
}

export function cloneExactOrder(order: ExactOrderSpec): ExactOrderSpec {
  const cloned: ExactOrderSpec = {
    lines: order.lines.map((line) => ({
      item_number: line.item_number,
      cases_needed: line.cases_needed,
    })),
  };

  if (order.simultaneous_items_picked !== undefined) {
    cloned.simultaneous_items_picked = order.simultaneous_items_picked;
  }
  if (order.planned_start_lead_time_s !== undefined) {
    cloned.planned_start_lead_time_s = order.planned_start_lead_time_s;
  }
  if (order.staging_slack_time_s !== undefined) {
    cloned.staging_slack_time_s = order.staging_slack_time_s;
  }

  return cloned;
}

export function sanitizeExactOrder(order: ExactOrderSpec): ExactOrderSpec {
  const sanitized: ExactOrderSpec = {
    lines: order.lines.map((line) => ({
      item_number: line.item_number.trim(),
      cases_needed: Number.isFinite(line.cases_needed)
        ? Math.max(1, Math.trunc(line.cases_needed))
        : 1,
    })),
  };

  if (
    typeof order.simultaneous_items_picked === 'number' &&
    Number.isFinite(order.simultaneous_items_picked)
  ) {
    sanitized.simultaneous_items_picked = Math.trunc(order.simultaneous_items_picked);
  }

  if (
    typeof order.planned_start_lead_time_s === 'number' &&
    Number.isFinite(order.planned_start_lead_time_s)
  ) {
    sanitized.planned_start_lead_time_s = order.planned_start_lead_time_s;
  }

  if (
    typeof order.staging_slack_time_s === 'number' &&
    Number.isFinite(order.staging_slack_time_s)
  ) {
    sanitized.staging_slack_time_s = order.staging_slack_time_s;
  }

  return sanitized;
}

export function sanitizeExactOrders(orders: ExactOrderSpec[]): ExactOrderSpec[] {
  return orders.map(sanitizeExactOrder);
}

function isTargetCubatureSummary(
  value: unknown,
): value is TargetCubatureSummary {
  return (
    typeof value === 'object' &&
    value !== null &&
    'max_load_volume_m3' in value &&
    'max_weight_kg' in value
  );
}

export function estimateExactOrderCubature(
  orderOrOrders: ExactOrderSpec | ExactOrderSpec[],
  availableItems: AvailableCatalogItem[],
  targetCubatureOrOptions?: TargetCubatureSummary | ExactOrderCatalogOptions | null,
  options?: ExactOrderCatalogOptions,
): ExactOrderCubatureEstimate {
  const orders = Array.isArray(orderOrOrders) ? orderOrOrders : [orderOrOrders];
  const targetCubature: TargetCubatureSummary | null = isTargetCubatureSummary(
    targetCubatureOrOptions,
  )
    ? targetCubatureOrOptions
    : null;
  const resolvedOptions: ExactOrderCatalogOptions | undefined =
    options ??
    (targetCubatureOrOptions && !isTargetCubatureSummary(targetCubatureOrOptions)
      ? targetCubatureOrOptions
      : undefined);

  const catalogBySku = new Map<string, AvailableCatalogItem>();
  for (const item of availableItems) {
    catalogBySku.set(item.item_number, item);
  }
  if (resolvedOptions?.knownCatalogItems) {
    for (const item of Object.values(resolvedOptions.knownCatalogItems)) {
      if (item && typeof item.item_number === 'string') {
        catalogBySku.set(item.item_number, item);
      }
    }
  }

  const aggregatedCases = new Map<string, number>();
  let totalCases = 0;

  for (const order of orders) {
    for (const line of order.lines ?? []) {
      const sku = line.item_number.trim();
      const cases =
        Number.isFinite(line.cases_needed) && line.cases_needed > 0
          ? Math.trunc(line.cases_needed)
          : 0;
      totalCases += cases;
      aggregatedCases.set(sku, (aggregatedCases.get(sku) ?? 0) + cases);
    }
  }

  let totalVolumeM3 = 0;
  let totalWeightKg = 0;
  let hasCatalogMatch = false;
  const unknownSkus: string[] = [];

  for (const [sku, cases] of aggregatedCases.entries()) {
    if (!sku) {
      continue;
    }
    const item = catalogBySku.get(sku);
    if (!item) {
      if (!resolvedOptions?.catalogIsTruncated) {
        unknownSkus.push(sku);
      }
      continue;
    }
    hasCatalogMatch = true;
    totalVolumeM3 += cases * item.case_volume_m3;
    totalWeightKg += cases * item.weight_kg_per_case;
  }

  const maxVol = targetCubature?.max_load_volume_m3 ?? 0;
  const maxWt = targetCubature?.max_weight_kg ?? 0;

  const hasValidVolLimit = Number.isFinite(maxVol) && maxVol > 0;
  const hasValidWtLimit = Number.isFinite(maxWt) && maxWt > 0;

  const exceedsVolume = hasValidVolLimit
    ? totalVolumeM3 > maxVol + CUBATURE_EPSILON
    : false;
  const exceedsWeight = hasValidWtLimit
    ? totalWeightKg > maxWt + CUBATURE_EPSILON
    : false;

  const volumePallets = hasValidVolLimit
    ? Math.ceil((totalVolumeM3 - CUBATURE_EPSILON) / maxVol)
    : 1;
  const weightPallets = hasValidWtLimit
    ? Math.ceil((totalWeightKg - CUBATURE_EPSILON) / maxWt)
    : 1;

  const estimatedPallets = Math.max(1, volumePallets, weightPallets);

  return {
    totalCases,
    totalVolumeM3,
    totalWeightKg,
    unknownSkus,
    exceedsVolume,
    exceedsWeight,
    estimatedPallets,
    hasCatalogMatch,
  };
}

export function validateExactOrders(
  orders: ExactOrderSpec[],
  availableItems?: AvailableCatalogItem[],
  labelPrefixOrOptions?: string | ExactOrderCatalogOptions,
  options?: ExactOrderCatalogOptions,
): string | null {
  const labelPrefix =
    typeof labelPrefixOrOptions === 'string'
      ? labelPrefixOrOptions
      : (labelPrefixOrOptions?.labelPrefix ?? options?.labelPrefix);
  const resolvedOptions: ExactOrderCatalogOptions | undefined =
    typeof labelPrefixOrOptions === 'object' && labelPrefixOrOptions !== null
      ? labelPrefixOrOptions
      : options;

  if (orders.length === 0) {
    return labelPrefix
      ? `${labelPrefix} must contain at least one picking order.`
      : 'At least one exact picking order is required.';
  }

  const knownItemsList = Object.values(resolvedOptions?.knownCatalogItems ?? {});
  const hasCatalogPopulation =
    (availableItems && availableItems.length > 0) || knownItemsList.length > 0;
  const catalogSkus = hasCatalogPopulation
    ? new Set<string>([
        ...(availableItems?.map((item) => item.item_number) ?? []),
        ...knownItemsList.map((item) => item.item_number),
      ])
    : null;
  const isTruncated = Boolean(resolvedOptions?.catalogIsTruncated);

  for (let orderIdx = 0; orderIdx < orders.length; orderIdx += 1) {
    const order = orders[orderIdx];
    const orderLabel = labelPrefix
      ? `${labelPrefix}, Order #${orderIdx + 1}`
      : `Order #${orderIdx + 1}`;

    if (!order.lines || order.lines.length === 0) {
      return `${orderLabel} must contain at least one SKU line.`;
    }

    for (let lineIdx = 0; lineIdx < order.lines.length; lineIdx += 1) {
      const line = order.lines[lineIdx];
      const lineLabel = `${orderLabel}, Line #${lineIdx + 1}`;
      const sku = typeof line.item_number === 'string' ? line.item_number.trim() : '';

      if (!sku) {
        return `${lineLabel}: SKU item number is required.`;
      }

      if (catalogSkus && !isTruncated && !catalogSkus.has(sku)) {
        return `${lineLabel}: Unknown SKU "${sku}" is not in the active catalog.`;
      }

      if (
        !Number.isFinite(line.cases_needed) ||
        !Number.isInteger(line.cases_needed) ||
        line.cases_needed < 1
      ) {
        return `${lineLabel}: Cases needed must be an integer >= 1.`;
      }
    }

    if (
      order.simultaneous_items_picked !== undefined &&
      order.simultaneous_items_picked !== null
    ) {
      if (
        !Number.isFinite(order.simultaneous_items_picked) ||
        !Number.isInteger(order.simultaneous_items_picked) ||
        order.simultaneous_items_picked < 1
      ) {
        return `${orderLabel}: Simultaneous items picked must be an integer >= 1.`;
      }
    }

    if (
      order.planned_start_lead_time_s !== undefined &&
      order.planned_start_lead_time_s !== null
    ) {
      if (
        !Number.isFinite(order.planned_start_lead_time_s) ||
        order.planned_start_lead_time_s < 0
      ) {
        return `${orderLabel}: Lead time must be >= 0 seconds.`;
      }
    }

    if (
      order.staging_slack_time_s !== undefined &&
      order.staging_slack_time_s !== null
    ) {
      if (
        !Number.isFinite(order.staging_slack_time_s) ||
        order.staging_slack_time_s <= 0
      ) {
        return `${orderLabel}: Slack time must be > 0 seconds.`;
      }
    }
  }

  return null;
}

export function validateAutoWaveConfigDraft(
  draft: AutoWaveDraftLike,
  availableItems?: AvailableCatalogItem[],
  options?: ExactOrderCatalogOptions,
): string | null {
  if (
    !Number.isFinite(draft.order_arrival_interval_s) ||
    draft.order_arrival_interval_s <= 0
  ) {
    return 'Wave arrival interval must be greater than 0 seconds.';
  }

  if (draft.strategy_name !== undefined && !draft.strategy_name.trim()) {
    return 'Generation strategy name must not be blank.';
  }

  if (
    !Number.isFinite(draft.avg_items_needed_per_order) ||
    draft.avg_items_needed_per_order <= 0
  ) {
    return 'Average items per order must be greater than 0.';
  }

  if (
    !Number.isFinite(draft.avg_cases_per_item) ||
    draft.avg_cases_per_item <= 0
  ) {
    return 'Average cases per item must be greater than 0.';
  }

  if (
    !Number.isFinite(draft.simultaneous_items_picked) ||
    !Number.isInteger(draft.simultaneous_items_picked) ||
    draft.simultaneous_items_picked < 1
  ) {
    return 'Simultaneous items picked must be an integer >= 1.';
  }

  if (
    !Number.isFinite(draft.planned_start_lead_time_s) ||
    draft.planned_start_lead_time_s < 0
  ) {
    return 'Planned start lead time must be >= 0 seconds.';
  }

  if (
    !Number.isFinite(draft.staging_slack_time_s) ||
    draft.staging_slack_time_s <= 0
  ) {
    return 'Staging slack time must be greater than 0 seconds.';
  }

  if (draft.auto_wave_batch_size !== null) {
    if (
      !Number.isFinite(draft.auto_wave_batch_size) ||
      !Number.isInteger(draft.auto_wave_batch_size) ||
      draft.auto_wave_batch_size < 1
    ) {
      return 'Auto wave batch size must be empty (auto) or an integer >= 1.';
    }
  }

  if (draft.auto_generate_pios && draft.auto_mode === 'exact_repeat') {
    const exactOrdersError = validateExactOrders(
      draft.exact_orders,
      availableItems,
      options,
    );
    if (exactOrdersError) {
      return exactOrdersError;
    }
  } else if (draft.exact_orders.length > 0) {
    const exactOrdersError = validateExactOrders(
      draft.exact_orders,
      availableItems,
      options,
    );
    if (exactOrdersError) {
      return exactOrdersError;
    }
  }

  if (draft.auto_generate_pios && draft.auto_mode === 'exact_queue') {
    if (draft.exact_wave_queue.length === 0) {
      return 'Exact Wave Queue mode requires at least one wave when automatic generation is enabled.';
    }
  }

  for (let waveIdx = 0; waveIdx < draft.exact_wave_queue.length; waveIdx += 1) {
    const waveError = validateExactOrders(
      draft.exact_wave_queue[waveIdx],
      availableItems,
      `Wave #${waveIdx + 1}`,
      options,
    );
    if (waveError) {
      return waveError;
    }
  }

  return null;
}
