/**
 * Digital Twin REST API Client.
 *
 * Typed HTTP wrappers for FastAPI backend endpoints:
 * - GET  /api/health
 * - GET  /api/profiles
 * - POST /api/profiles/load
 * - POST /api/simulation/{profile_id}/control
 * - GET  /api/simulation/{profile_id}/orders/config
 * - GET  /api/simulation/{profile_id}/catalog
 * - PUT  /api/simulation/{profile_id}/orders/config
 * - POST /api/simulation/{profile_id}/orders/generate
 * - GET  /api/simulation/{profile_id}/state
 * - GET  /api/simulation/{profile_id}/timeline
 * - GET  /api/simulation/{profile_id}/checkpoints
 * - POST /api/simulation/{profile_id}/checkpoints
 * - POST /api/simulation/{profile_id}/checkpoints/{checkpoint_id}/branch
 * - POST /api/simulation/{profile_id}/states/branch
 * - GET  /api/simulation/{profile_id}/statistics
 * - GET  /api/simulation/{profile_id}/entities/{entity_id}
 * - GET  /api/simulation/{profile_id}/zones/{zone_id}
 * - GET  /api/simulation/{profile_id}/orders/timeline
 * - GET  /api/simulation/{profile_id}/export/repacking.yaml
 */

import type {
  BranchAtTimeRequest,
  BranchCheckpointRequest,
  BranchStateResponse,
  CatalogSearchResponse,
  CheckpointResponse,
  CheckpointSummaryDTO,
  CreateCheckpointRequest,
  EntityInspectorDetail,
  GenerateOrdersRequest,
  GenerateOrdersResponse,
  LoadProfileRequest,
  OrderTimelineResponse,
  PIOConfigResponse,
  ProfileWithStatesDTO,
  RepackingExportOptions,
  RepackingExportResult,
  SimulationControlRequest,
  SimulationStatisticsResponse,
  TimelineResponse,
  UpdatePIOConfigRequest,
  WarehouseSnapshotPayload,
  ZoneDetailQueryOptions,
  ZoneDetailResponse,
} from '../types/warehouse';

export class ApiError extends Error {
  public status: number;
  public details: unknown;

  constructor(status: number, message: string, details?: unknown) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.details = details;
  }
}

export interface HealthResponse {
  status: string;
  version?: string;
  runner_count?: number;
}

const getBaseUrl = (): string => {
  if (typeof import.meta !== 'undefined' && import.meta.env?.VITE_API_BASE_URL) {
    return import.meta.env.VITE_API_BASE_URL.replace(/\/+$/, '');
  }
  return '/api';
};

function formatValidationDetail(detail: unknown[]): string {
  return detail
    .map((entry) => {
      if (typeof entry === 'string') {
        return entry.trim();
      }
      if (entry && typeof entry === 'object') {
        const { loc, msg } = entry as { loc?: unknown; msg?: unknown };
        const msgText =
          typeof msg === 'string' && msg.trim().length > 0 ? msg.trim() : null;
        if (Array.isArray(loc) && msgText) {
          const filteredLoc =
            loc[0] === 'body' || loc[0] === 'query' ? loc.slice(1) : loc;
          const path = filteredLoc
            .map((part) => String(part))
            .filter((part) => part.length > 0)
            .join('.');
          return path ? `${path}: ${msgText}` : msgText;
        }
        if (msgText) {
          return msgText;
        }
        return JSON.stringify(entry);
      }
      return String(entry);
    })
    .filter((part) => part.length > 0)
    .join('; ');
}

async function buildApiError(response: Response): Promise<ApiError> {
  let errorDetails: unknown = null;
  let errorMessage = `HTTP ${response.status}: ${response.statusText}`;

  try {
    const text = await response.text();
    try {
      errorDetails = JSON.parse(text);
      if (errorDetails && typeof errorDetails === 'object') {
        const { detail, message } = errorDetails as {
          detail?: unknown;
          message?: unknown;
        };
        if (typeof detail === 'string') {
          errorMessage = detail;
        } else if (Array.isArray(detail) && detail.length > 0) {
          const formatted = formatValidationDetail(detail);
          if (formatted) {
            errorMessage = formatted;
          }
        } else if (typeof message === 'string') {
          errorMessage = message;
        }
      }
    } catch {
      if (text) {
        errorMessage = text;
      }
    }
  } catch {
    // Ignore text decoding failure
  }

  return new ApiError(response.status, errorMessage, errorDetails);
}

async function request<T>(endpoint: string, options: RequestInit = {}): Promise<T> {
  const baseUrl = getBaseUrl();
  const url = `${baseUrl}${endpoint.startsWith('/') ? endpoint : `/${endpoint}`}`;

  const defaultHeaders: Record<string, string> = {
    Accept: 'application/json',
  };

  if (options.body && typeof options.body === 'string') {
    defaultHeaders['Content-Type'] = 'application/json';
  }

  const response = await fetch(url, {
    ...options,
    headers: {
      ...defaultHeaders,
      ...options.headers,
    },
  });

  if (!response.ok) {
    throw await buildApiError(response);
  }

  return (await response.json()) as T;
}

/**
 * Health check endpoint for backend readiness.
 */
export async function getHealth(): Promise<HealthResponse> {
  return request<HealthResponse>('/health');
}

/**
 * Lists all available warehouse configurations and their saved states.
 */
export async function getProfiles(): Promise<ProfileWithStatesDTO[]> {
  return request<ProfileWithStatesDTO[]>('/profiles');
}

/**
 * Loads a profile and creates a new state or resumes an existing one.
 */
export async function loadProfile(req: LoadProfileRequest): Promise<WarehouseSnapshotPayload> {
  return request<WarehouseSnapshotPayload>('/profiles/load', {
    method: 'POST',
    body: JSON.stringify(req),
  });
}

/**
 * Dispatches control commands (start, pause, resume, step, speed, save_state, rewind) to profile.
 */
export async function controlSimulation(
  profileId: string,
  req: SimulationControlRequest,
): Promise<WarehouseSnapshotPayload> {
  return request<WarehouseSnapshotPayload>(
    `/simulation/${encodeURIComponent(profileId)}/control`,
    {
      method: 'POST',
      body: JSON.stringify(req),
    },
  );
}

/**
 * Fetches live PIO generator configuration, wave state, and catalog metadata.
 */
export async function getOrdersConfig(
  profileId: string,
  options?: { includeCatalog?: boolean },
): Promise<PIOConfigResponse> {
  const params = new URLSearchParams();
  if (options?.includeCatalog !== undefined) {
    params.set('include_catalog', options.includeCatalog ? 'true' : 'false');
  }
  const query = params.toString() ? `?${params.toString()}` : '';
  return request<PIOConfigResponse>(
    `/simulation/${encodeURIComponent(profileId)}/orders/config${query}`,
  );
}

/**
 * Searches and paginates the active warehouse SKU catalog server-side.
 */
export async function searchCatalog(
  profileId: string,
  options?: {
    q?: string;
    abcClass?: 'A' | 'B' | 'C';
    limit?: number;
    offset?: number;
  },
): Promise<CatalogSearchResponse> {
  const params = new URLSearchParams();
  if (options?.q !== undefined && options.q.length > 0) {
    params.set('q', options.q);
  }
  if (options?.abcClass) {
    params.set('abc_class', options.abcClass);
  }
  if (options?.limit !== undefined && options?.limit !== null) {
    params.set('limit', options.limit.toString());
  }
  if (options?.offset !== undefined && options?.offset !== null) {
    params.set('offset', options.offset.toString());
  }
  const query = params.toString() ? `?${params.toString()}` : '';
  return request<CatalogSearchResponse>(
    `/simulation/${encodeURIComponent(profileId)}/catalog${query}`,
  );
}

/**
 * Updates live PIO generator configuration and wave scheduling controls.
 */
export async function updateOrdersConfig(
  profileId: string,
  req: UpdatePIOConfigRequest,
): Promise<PIOConfigResponse> {
  return request<PIOConfigResponse>(
    `/simulation/${encodeURIComponent(profileId)}/orders/config`,
    {
      method: 'PUT',
      body: JSON.stringify(req),
    },
  );
}

/**
 * Triggers on-demand generation of picking orders (PIOs).
 */
export async function generateOrders(
  profileId: string,
  req: GenerateOrdersRequest,
): Promise<GenerateOrdersResponse> {
  return request<GenerateOrdersResponse>(
    `/simulation/${encodeURIComponent(profileId)}/orders/generate`,
    {
      method: 'POST',
      body: JSON.stringify(req),
    },
  );
}

/**
 * Fetches point-in-time warehouse snapshot (live or historical reconstruction).
 */
export async function getSimulationState(
  profileId: string,
  simTime?: number,
  stateId?: string,
): Promise<WarehouseSnapshotPayload> {
  const params = new URLSearchParams();
  if (simTime !== undefined && simTime !== null) {
    params.set('sim_time', simTime.toString());
  }
  if (stateId) {
    params.set('state_id', stateId);
  }
  const query = params.toString() ? `?${params.toString()}` : '';
  return request<WarehouseSnapshotPayload>(
    `/simulation/${encodeURIComponent(profileId)}/state${query}`,
  );
}

/**
 * Fetches time-series data and event markers for historical replay timeline.
 */
export async function getTimeline(
  profileId: string,
  stateId?: string,
  maxPoints?: number,
  includePerItem?: boolean,
): Promise<TimelineResponse> {
  const params = new URLSearchParams();
  if (stateId) {
    params.set('state_id', stateId);
  }
  if (maxPoints !== undefined && maxPoints !== null) {
    params.set('max_points', maxPoints.toString());
  }
  if (includePerItem !== undefined) {
    params.set('include_per_item', includePerItem ? 'true' : 'false');
  }
  const query = params.toString() ? `?${params.toString()}` : '';
  return request<TimelineResponse>(
    `/simulation/${encodeURIComponent(profileId)}/timeline${query}`,
  );
}

/**
 * Fetches deep inspection detail for an entity (LU, Station, Order, Zone).
 */
export async function getEntityDetail(
  profileId: string,
  entityId: string,
  simTime?: number,
): Promise<EntityInspectorDetail> {
  const params = new URLSearchParams();
  if (simTime !== undefined && simTime !== null) {
    params.set('sim_time', simTime.toString());
  }
  const query = params.toString() ? `?${params.toString()}` : '';
  return request<EntityInspectorDetail>(
    `/simulation/${encodeURIComponent(profileId)}/entities/${encodeURIComponent(entityId)}${query}`,
  );
}

/**
 * Fetches inventory, station, and queue details for a warehouse zone (auto-paginated on large catalogs).
 */
export async function getZoneDetail(
  profileId: string,
  zoneId: string,
  options?: ZoneDetailQueryOptions,
): Promise<ZoneDetailResponse> {
  const params = new URLSearchParams();
  if (options?.simTime !== undefined && options?.simTime !== null) {
    params.set('sim_time', options.simTime.toString());
  }
  if (options?.stateId) {
    params.set('state_id', options.stateId);
  }
  if (options?.limit !== undefined && options?.limit !== null) {
    params.set('limit', options.limit.toString());
  }
  if (options?.offset !== undefined && options?.offset !== null) {
    params.set('offset', options.offset.toString());
  }
  if (options?.search) {
    params.set('search', options.search);
  }
  if (options?.luType) {
    params.set('lu_type', options.luType);
  }
  if (options?.skuFilter) {
    params.set('sku_filter', options.skuFilter);
  }
  if (options?.skuLimit !== undefined && options?.skuLimit !== null) {
    params.set('sku_limit', options.skuLimit.toString());
  }
  if (options?.skuOffset !== undefined && options?.skuOffset !== null) {
    params.set('sku_offset', options.skuOffset.toString());
  }
  if (options?.skuSearch) {
    params.set('sku_search', options.skuSearch);
  }
  const query = params.toString() ? `?${params.toString()}` : '';
  return request<ZoneDetailResponse>(
    `/simulation/${encodeURIComponent(profileId)}/zones/${encodeURIComponent(zoneId)}${query}`,
  );
}

/**
 * Fetches continuous sim_time order processing timeline and stage spans across PIOs.
 */
export async function getOrderTimeline(
  profileId: string,
  options?: {
    stateId?: string;
    status?: string;
    stage?: string;
    limit?: number;
    offset?: number;
  },
): Promise<OrderTimelineResponse> {
  const params = new URLSearchParams();
  if (options?.stateId) {
    params.set('state_id', options.stateId);
  }
  if (options?.status) {
    params.set('status', options.status);
  }
  if (options?.stage) {
    params.set('stage', options.stage);
  }
  if (options?.limit !== undefined && options?.limit !== null) {
    params.set('limit', options.limit.toString());
  }
  if (options?.offset !== undefined && options?.offset !== null) {
    params.set('offset', options.offset.toString());
  }
  const query = params.toString() ? `?${params.toString()}` : '';
  return request<OrderTimelineResponse>(
    `/simulation/${encodeURIComponent(profileId)}/orders/timeline${query}`,
  );
}

/**
 * Lists all checkpoints for the active state or a specified state within a profile.
 */
export async function listCheckpoints(
  profileId: string,
  stateId?: string,
): Promise<CheckpointSummaryDTO[]> {
  const params = new URLSearchParams();
  if (stateId) {
    params.set('state_id', stateId);
  }
  const query = params.toString() ? `?${params.toString()}` : '';
  return request<CheckpointSummaryDTO[]>(
    `/simulation/${encodeURIComponent(profileId)}/checkpoints${query}`,
  );
}

/**
 * Saves a manual checkpoint at live or historical sim_time without mutating live progress.
 */
export async function createCheckpoint(
  profileId: string,
  req: CreateCheckpointRequest = {},
): Promise<CheckpointResponse> {
  return request<CheckpointResponse>(
    `/simulation/${encodeURIComponent(profileId)}/checkpoints`,
    {
      method: 'POST',
      body: JSON.stringify(req),
    },
  );
}

/**
 * Non-destructively creates a branched simulation state from an existing checkpoint.
 */
export async function branchFromCheckpoint(
  profileId: string,
  checkpointId: string,
  req: BranchCheckpointRequest = {},
): Promise<BranchStateResponse> {
  return request<BranchStateResponse>(
    `/simulation/${encodeURIComponent(profileId)}/checkpoints/${encodeURIComponent(checkpointId)}/branch`,
    {
      method: 'POST',
      body: JSON.stringify(req),
    },
  );
}

/**
 * Non-destructively creates a checkpoint (if needed) and branches at a historical sim_time.
 */
export async function branchAtTime(
  profileId: string,
  req: BranchAtTimeRequest,
): Promise<BranchStateResponse> {
  return request<BranchStateResponse>(
    `/simulation/${encodeURIComponent(profileId)}/states/branch`,
    {
      method: 'POST',
      body: JSON.stringify(req),
    },
  );
}

/**
 * Fetches current point-in-time extended statistics alongside historical time-series data.
 */
export async function getStatistics(
  profileId: string,
  options?: {
    stateId?: string;
    simTime?: number;
    maxPoints?: number;
    skus?: string[];
    topN?: number;
  },
): Promise<SimulationStatisticsResponse> {
  const params = new URLSearchParams();
  if (options?.stateId) {
    params.set('state_id', options.stateId);
  }
  if (options?.simTime !== undefined && options?.simTime !== null) {
    params.set('sim_time', options.simTime.toString());
  }
  if (options?.maxPoints !== undefined && options?.maxPoints !== null) {
    params.set('max_points', options.maxPoints.toString());
  }
  if (options?.skus && options.skus.length > 0) {
    for (const sku of options.skus) {
      const trimmed = sku.trim();
      if (trimmed.length > 0) {
        params.append('skus', trimmed);
      }
    }
  }
  if (options?.topN !== undefined && options?.topN !== null) {
    params.set('top_n', options.topN.toString());
  }
  const query = params.toString() ? `?${params.toString()}` : '';
  return request<SimulationStatisticsResponse>(
    `/simulation/${encodeURIComponent(profileId)}/statistics${query}`,
  );
}

/**
 * Exports the Section 5.1 discrete time-bucket repacking optimization state as YAML.
 */
export async function exportRepackingYaml(
  profileId: string,
  options?: RepackingExportOptions,
): Promise<RepackingExportResult> {
  const params = new URLSearchParams();

  if (options?.stateId) {
    params.set('state_id', options.stateId);
  }

  const numericParams: Array<[string, number | undefined]> = [
    ['sim_time', options?.simTime],
    ['t_bucket_duration', options?.tBucketDuration],
    ['t_max', options?.tMax],
    ['safety_limit_s_lim', options?.safetyLimitSLim],
    ['max_station_spread_z_delta', options?.maxStationSpreadZDelta],
    ['time_limit_seconds', options?.timeLimitSeconds],
    ['w1', options?.w1],
    ['w2', options?.w2],
    ['w3', options?.w3],
    ['w4', options?.w4],
    ['alpha_1_normal_penalty', options?.alpha1NormalPenalty],
    ['alpha_2_safety_penalty', options?.alpha2SafetyPenalty],
  ];
  for (const [key, value] of numericParams) {
    if (value !== undefined && value !== null) {
      params.set(key, value.toString());
    }
  }

  if (options?.solverStrategy !== undefined && options.solverStrategy.trim().length > 0) {
    params.set('solver_strategy', options.solverStrategy.trim());
  }
  if (options?.runId !== undefined && options.runId.trim().length > 0) {
    params.set('run_id', options.runId.trim());
  }
  if (options?.objectiveWeights && options.objectiveWeights.length > 0) {
    for (const weight of options.objectiveWeights) {
      params.append('objective_weights', weight.toString());
    }
  }
  if (options?.demandTimeBasis) {
    params.set('demand_time_basis', options.demandTimeBasis);
  }

  const booleanParams: Array<[string, boolean | undefined]> = [
    ['strict_deadline_mode', options?.strictDeadlineMode],
    ['include_derived_fields', options?.includeDerivedFields],
    ['only_active_items', options?.onlyActiveItems],
  ];
  for (const [key, value] of booleanParams) {
    if (value !== undefined && value !== null) {
      params.set(key, String(value));
    }
  }

  const query = params.toString() ? `?${params.toString()}` : '';
  const url = `${getBaseUrl()}/simulation/${encodeURIComponent(profileId)}/export/repacking.yaml${query}`;

  const response = await fetch(url, {
    headers: {
      Accept: 'application/x-yaml, text/yaml, application/json',
    },
  });

  if (!response.ok) {
    throw await buildApiError(response);
  }

  const yamlContent = await response.text();
  const contentDisposition =
    response.headers?.get?.('content-disposition') ??
    response.headers?.get?.('Content-Disposition') ??
    null;
  const filenameMatch = contentDisposition?.match(/filename="?([^";\n]+)"?/i);
  const filename = filenameMatch?.[1]?.trim() || `${profileId}_repacking.yaml`;

  return { yamlContent, filename };
}

/**
 * Triggers a browser file download for an exported Section 5.1 YAML payload.
 */
export function triggerYamlFileDownload(yamlContent: string, filename: string): void {
  const blob = new Blob([yamlContent], { type: 'application/x-yaml;charset=utf-8' });
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = filename || 'repacking_export.yaml';
  link.style.display = 'none';
  document.body.appendChild(link);
  try {
    link.click();
  } finally {
    document.body.removeChild(link);
    URL.revokeObjectURL(url);
  }
}

export const api = {
  getHealth,
  getProfiles,
  loadProfile,
  controlSimulation,
  getOrdersConfig,
  searchCatalog,
  updateOrdersConfig,
  generateOrders,
  getSimulationState,
  getTimeline,
  listCheckpoints,
  createCheckpoint,
  branchFromCheckpoint,
  branchAtTime,
  getStatistics,
  getEntityDetail,
  getZoneDetail,
  getOrderTimeline,
  exportRepackingYaml,
  triggerYamlFileDownload,
};

export default api;
