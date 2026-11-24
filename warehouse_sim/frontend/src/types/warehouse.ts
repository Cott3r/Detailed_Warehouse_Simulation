/**
 * Warehouse Digital Twin TypeScript Data Contracts.
 * Authoritative types mirroring backend models from:
 * - warehouse_sim/src/models.py
 * - warehouse_sim/src/simulation/recorder.py
 * - warehouse_sim/backend/schemas.py
 * - warehouse_sim/src/services/sim_service.py
 */

// =============================================================================
// Domain Enums & String Literals
// =============================================================================

export type LoadingAidType = 'PALLET' | 'TRAY';

export type StationType = 'REPACKING' | 'PICKING';

export type OperatorType = 'ROBOT' | 'WORKER';

export type SimulationRunStatus =
  | 'INITIALIZED'
  | 'RUNNING'
  | 'PAUSED'
  | 'SAVED'
  | 'COMPLETED';

export type StationVisualStatus =
  | 'IDLE'
  | 'WAITING_FOR_LU'
  | 'REPACKING'
  | 'PICKING'
  | 'BLOCKED_BY_RESERVE_CAPACITY';

export type CorridorId =
  | 'CORRIDOR_A_FORWARD'
  | 'CORRIDOR_A_RETURN'
  | 'CORRIDOR_B'
  | 'CORRIDOR_C'
  | 'CORRIDOR_D';

export type CheckpointType = 'GENESIS' | 'AUTO' | 'MANUAL';

export type HealthLevel = 'EMERALD' | 'AMBER' | 'CRIMSON';

export type SimMode = 'LIVE' | 'REPLAY';

export type EntityType = 'LU' | 'STATION' | 'ZONE' | 'RPO' | 'PIO' | 'TPO';

export type CanonicalZoneId =
  | 'ZONE_1_HIGH_BAY'
  | 'ZONE_2_REPACKING'
  | 'ZONE_3_SCP_RESERVE'
  | 'ZONE_4_PICKING'
  | 'ZONE_5_SHIPPING_BUFFER';

export type ZoneSlug =
  | 'high-bay'
  | 'repacking'
  | 'picking-reserve'
  | 'picking'
  | 'shipping-buffer';

export type OrderStatus =
  | 'PLANNED'
  | 'RELEASED'
  | 'WAITING_FOR_TRANSPORT'
  | 'IN_PROGRESS'
  | 'COMPLETED'
  | 'BLOCKED'
  | 'CANCELLED';

export type OrderLifecycleStage =
  | 'PLANNED'
  | 'REPACKING'
  | 'PICKING'
  | 'SHIPPING'
  | 'SHIPPED'
  | 'BLOCKED';

export type OrderStageStatus = 'PENDING' | 'ACTIVE' | 'COMPLETED' | 'BLOCKED';

export type AutoGenerationMode = 'statistical' | 'exact_repeat' | 'exact_queue';

export type ManualOrderGenerationMode = 'statistical' | 'exact';

export type SKUCountDistribution = 'POISSON' | 'NORMAL' | 'FIXED';

export type CasesPerItemDistribution = 'POISSON' | 'NORMAL' | 'UNIFORM' | 'FIXED';

export type QueueExhaustedBehavior = 'stop' | 'fallback_statistical';

export type OrderModalTab = 'manual' | 'auto';

// =============================================================================
// Inventory & Loading Unit DTOs
// =============================================================================

export interface SKUBreakdownItem {
  item_id: string;
  item_number: string;
  item_name: string;
  abc_class: 'A' | 'B' | 'C';
  pallet_count: number;
  full_pallet_count: number;
  partial_pallet_count: number;
  total_cases: number;
}

export interface StationaryLUSummary {
  lu_id: string;
  lu_barcode: string;
  loading_aid_type: LoadingAidType;
  is_full_pallet: boolean;
  is_homogeneous: boolean;
  is_robot_compatible: boolean;
  item_number: string;
  pkv_code: string;
  cubature_name: string;
  quantity_cases: number;
  quantity_layers: number;
  current_load_volume_m3: number;
  max_load_volume_m3: number;
  allocated_order_number?: string | null;
  enter_sim_time: number;
}

export interface InTransitLU {
  lu_id: string;
  lu_barcode: string;
  tpo_id: string;
  tpo_number: string;
  related_order_number?: string | null;
  loading_aid_type: LoadingAidType;
  is_full_pallet: boolean;
  is_homogeneous: boolean;
  item_number: string;
  pkv_code: string;
  quantity_cases: number;
  quantity_layers: number;
  corridor_id: CorridorId;
  source_zone: string;
  target_zone: string;
  start_sim_time: number;
  end_sim_time: number;
  /** Normalized transit progress from 0.0 (source) to 1.0 (destination). */
  progress: number;
  /** 0-indexed corridor lane index when traveling on a multi-lane corridor. */
  lane_index?: number | null;
}

export interface QueuedLU {
  tpo_id: string;
  tpo_number: string;
  related_order_number?: string | null;
  loading_aid_type: LoadingAidType;
  item_number: string;
  quantity_cases: number;
  source_zone: string;
  target_zone: string;
  priority: number;
  release_time: number;
}

export interface CorridorTelemetry {
  corridor_id: CorridorId;
  source_zone: string;
  target_zone: string;
  direction: 'FORWARD' | 'RETURN' | 'UNIDIRECTIONAL';
  loading_aid_type: LoadingAidType;
  active_transit_count: number;
  flow_rate_lus_per_min: number;
  high_speed_aggregated_mode: boolean;
  in_transit_lus: InTransitLU[];
  lane_count?: number | null;
  queued_count?: number;
  queued_lus?: QueuedLU[];
}

export interface StationCardState {
  station_id: string;
  station_code: string;
  station_type: StationType;
  operator_type: OperatorType;
  status: StationVisualStatus;
  active_order_id?: string | null;
  active_order_number?: string | null;
  current_lu_id?: string | null;
  current_lu_barcode?: string | null;
  progress_completed: number;
  progress_total: number;
  progress_pct: number;
  planned_start_time?: number | null;
  latest_finish_time?: number | null;
  staging_countdown_s?: number | null;
}

// =============================================================================
// Zone States
// =============================================================================

export interface HighBayZoneState {
  zone_id: 'ZONE_1_HIGH_BAY';
  total_pallets: number;
  full_pallets_count: number;
  partial_pallets_count: number;
  total_cases: number;
  active_sku_count?: number | null;
  is_truncated?: boolean;
  sku_breakdown: SKUBreakdownItem[];
  sample_lus: StationaryLUSummary[];
}

export interface SCPReserveZoneState {
  zone_id: 'ZONE_3_SCP_RESERVE';
  current_trays: number;
  inbound_reserved_trays: number;
  max_trays: number;
  utilization_pct: number;
  hours_of_supply: number;
  target_hours_of_supply: number;
  health_level: HealthLevel;
  stocked_sku_count?: number | null;
  is_truncated?: boolean;
  sku_tray_counts: Record<string, number>;
  total_cases?: number;
  sku_case_counts?: Record<string, number>;
  sample_trays: StationaryLUSummary[];
}

export interface ShippingBufferZoneState {
  zone_id: 'ZONE_5_SHIPPING_BUFFER';
  completed_pallets_count: number;
  total_cases_shipped: number;
  on_time_pct: number;
  outbound_pallets: StationaryLUSummary[];
}

// =============================================================================
// Extended Simulation Statistics & Root Snapshot Wire Payload
// =============================================================================

export interface ExtendedSimulationStatistics {
  high_bay_pallets_total: number;
  high_bay_pallets_by_item: Record<string, number>;
  scp_reserve_cases_total: number;
  scp_reserve_cases_by_item: Record<string, number>;
  active_repacking_stations: number;
  active_tpos: number;
  active_picking_stations: number;
}

export interface WarehouseSnapshotPayload {
  profile_id: string;
  profile_name: string;
  state_id: string;
  state_name: string;
  mode: SimMode;
  run_status: SimulationRunStatus;
  sim_time: number;
  sim_time_formatted: string;
  speed_multiplier: number;
  high_speed_aggregation_active: boolean;
  high_bay_zone: HighBayZoneState;
  repacking_stations: StationCardState[];
  scp_reserve_zone: SCPReserveZoneState;
  picking_stations: StationCardState[];
  shipping_buffer_zone: ShippingBufferZoneState;
  corridors: Record<CorridorId, CorridorTelemetry>;
  extended_statistics?: ExtendedSimulationStatistics;
}

// =============================================================================
// Historical Replay & Timeline DTOs
// =============================================================================

export interface TimelinePoint {
  sim_time: number;
  scp_reserve_trays: number;
  scp_reserve_utilization_pct: number;
  hours_of_supply: number;
  high_bay_pallets_total?: number;
  high_bay_pallets_by_item?: Record<string, number>;
  scp_reserve_cases_total?: number;
  scp_reserve_cases_by_item?: Record<string, number>;
  active_repacking_stations?: number;
  active_tpos?: number;
  active_picking_stations?: number;
}

export interface TimelineEventMarker {
  sim_time: number;
  marker_type: 'CHECKPOINT' | 'CAPACITY_BOTTLENECK' | 'PIO_WAVE';
  label: string;
}

export interface TimelineResponse {
  profile_id: string;
  state_id: string;
  min_sim_time: number;
  max_sim_time: number;
  current_sim_time: number;
  max_trays: number;
  target_hours_of_supply: number;
  series: TimelinePoint[];
  markers: TimelineEventMarker[];
}

// =============================================================================
// REST API Request & Response Schemas
// =============================================================================

export interface CheckpointSummaryDTO {
  checkpoint_id: string;
  active_state_id: string;
  snapshot_state_id: string;
  checkpoint_name: string;
  checkpoint_type: CheckpointType;
  sim_time: number;
  event_seq_at_snapshot: number;
  state_digest: string;
  created_at: string;
  parent_checkpoint_id?: string | null;
}

export interface StateSummaryDTO {
  state_id: string;
  profile_name: string;
  state_name: string;
  sim_time: number;
  speed_multiplier: number;
  status: SimulationRunStatus;
  hours_of_supply: number;
  master_seed: number;
  state_digest: string;
  created_at: string;
  updated_at: string;
  parent_state_id?: string | null;
  parent_checkpoint_id?: string | null;
  genesis_checkpoint_id?: string | null;
}

export interface SavedStateItem {
  state_id: string;
  state_name: string;
  sim_time: number;
  status: SimulationRunStatus;
  created_at: string;
  updated_at: string;
  parent_state_id?: string | null;
  parent_checkpoint_id?: string | null;
  genesis_checkpoint_id?: string | null;
  speed_multiplier?: number;
  master_seed?: number | null;
  checkpoints: CheckpointSummaryDTO[];
}

export interface ProfileWithStatesDTO {
  profile_id?: string | null;
  profile_name: string;
  active_state_id?: string | null;
  config_yaml?: string | null;
  saved_states: SavedStateItem[];
}

export interface LoadProfileRequest {
  profile_name: string;
  yaml_path?: string | null;
  state_id?: string | null;
  checkpoint_id?: string | null;
  new_state_name?: string | null;
  create_new?: boolean;
  master_seed?: number | null;
}

export interface SimulationControlRequest {
  action:
    | 'start'
    | 'pause'
    | 'resume'
    | 'step'
    | 'save_state'
    | 'set_speed'
    | 'rewind'
    | 'restart'
    | 'branch';
  speed?: number;
  step_seconds?: number;
  checkpoint_name?: string;
  target_sim_time?: number;
  checkpoint_id?: string | null;
  new_state_name?: string | null;
}

export interface CreateCheckpointRequest {
  checkpoint_name?: string | null;
  target_sim_time?: number | null;
  state_id?: string | null;
}

export interface CheckpointResponse {
  checkpoint: CheckpointSummaryDTO;
  snapshot: WarehouseSnapshotPayload;
}

export interface BranchCheckpointRequest {
  new_state_name?: string | null;
  activate?: boolean;
}

export interface BranchAtTimeRequest {
  target_sim_time: number;
  new_state_name?: string | null;
  checkpoint_name?: string | null;
  state_id?: string | null;
  activate?: boolean;
}

export interface BranchStateResponse {
  state: StateSummaryDTO;
  source_checkpoint_id: string;
  snapshot: WarehouseSnapshotPayload;
}

export interface SimulationStatisticsResponse {
  profile_id: string;
  state_id: string;
  sim_time: number;
  mode: SimMode;
  current: ExtendedSimulationStatistics;
  min_sim_time: number;
  max_sim_time: number;
  series: TimelinePoint[];
  markers: TimelineEventMarker[];
  catalog_sku_count?: number | null;
  hb_active_sku_count?: number | null;
  scp_active_sku_count?: number | null;
  is_truncated?: boolean;
}

export interface ExactOrderLineSpec {
  item_number: string;
  cases_needed: number;
}

export interface ExactOrderSpec {
  lines: ExactOrderLineSpec[];
  simultaneous_items_picked?: number | null;
  planned_start_lead_time_s?: number | null;
  staging_slack_time_s?: number | null;
}

export interface AvailableCatalogItem {
  item_number: string;
  name: string;
  abc_class: 'A' | 'B' | 'C';
  weight_kg_per_case: number;
  default_pkv_code: string;
  cases_per_layer: number;
  layers_per_pallet: number;
  case_volume_m3: number;
}

export interface TargetCubatureSummary {
  name: string;
  loading_aid_code: string;
  max_load_volume_m3: number;
  max_weight_kg: number;
}

export interface PIOConfigResponse {
  profile_id: string;
  state_id: string;
  sim_time: number;
  auto_generate_pios: boolean;
  auto_mode: AutoGenerationMode;
  auto_wave_batch_size: number | null;
  order_arrival_interval_s: number;
  strategy_name: string;
  avg_items_needed_per_order: number;
  sku_count_distribution: SKUCountDistribution;
  avg_cases_per_item: number;
  cases_per_item_distribution: CasesPerItemDistribution;
  simultaneous_items_picked: number;
  planned_start_lead_time_s: number;
  staging_slack_time_s: number;
  target_outbound_cubature: string;
  random_seed: number;
  custom_options: Record<string, unknown>;
  exact_orders: ExactOrderSpec[];
  exact_wave_queue: ExactOrderSpec[][];
  queue_exhausted_behavior: QueueExhaustedBehavior;
  exact_wave_cursor: number;
  remaining_exact_waves: number;
  next_wave_sim_time: number | null;
  target_cubature: TargetCubatureSummary;
  available_items: AvailableCatalogItem[];
  catalog_total_count?: number;
  catalog_is_truncated?: boolean;
  picking_station_count?: number | null;
  fastest_picking_case_time_s?: number | null;
  picking_reserve_to_station_transit_s?: number | null;
  snapshot?: WarehouseSnapshotPayload | null;
}

export interface CatalogSearchResponse {
  profile_id: string;
  state_id: string;
  total_count: number;
  filtered_count: number;
  limit: number;
  offset: number;
  has_more: boolean;
  items: AvailableCatalogItem[];
}

export interface UpdatePIOConfigRequest {
  auto_generate_pios?: boolean;
  auto_mode?: AutoGenerationMode;
  auto_wave_batch_size?: number | null;
  order_arrival_interval_s?: number;
  strategy_name?: string;
  avg_items_needed_per_order?: number;
  sku_count_distribution?: SKUCountDistribution;
  avg_cases_per_item?: number;
  cases_per_item_distribution?: CasesPerItemDistribution;
  simultaneous_items_picked?: number;
  planned_start_lead_time_s?: number;
  staging_slack_time_s?: number;
  target_outbound_cubature?: string;
  random_seed?: number;
  custom_options?: Record<string, unknown>;
  exact_orders?: ExactOrderSpec[];
  exact_wave_queue?: ExactOrderSpec[][];
  queue_exhausted_behavior?: QueueExhaustedBehavior;
  reset_exact_wave_cursor?: boolean | null;
  reschedule_pending_wave?: boolean;
}

export interface GenerateOrdersRequest {
  count?: number;
  mode?: ManualOrderGenerationMode;
  strategy_name?: string;
  avg_items_needed?: number;
  sku_count_distribution?: SKUCountDistribution;
  avg_cases_per_item?: number;
  cases_per_item_distribution?: CasesPerItemDistribution;
  simultaneous_items_picked?: number;
  planned_start_lead_time_s?: number;
  staging_slack_time_s?: number;
  exact_orders?: ExactOrderSpec[];
  max_concurrent_orders?: number;
  stagger_gap_s?: number;
}

export interface GenerateOrdersResponse {
  generated_count: number;
  pio_numbers: string[];
  snapshot: WarehouseSnapshotPayload;
}

export interface EntityInspectorDetail {
  entity_id: string;
  entity_type: EntityType;
  name: string;
  status?: string | null;
  general_info: Record<string, unknown>;
  packaging_version?: Record<string, unknown> | null;
  cubature?: Record<string, unknown> | null;
  order_lineage?: Record<string, unknown> | null;
  items?: Array<Record<string, unknown>> | null;
  raw_data?: Record<string, unknown> | null;
}

// =============================================================================
// Zone Detail & Continuous Order Timeline DTOs
// =============================================================================

export interface ZoneStationDetail {
  station_id: string;
  station_code: string;
  station_type: StationType;
  operator_type: OperatorType;
  status: StationVisualStatus;
  is_busy: boolean;
  active_order_id?: string | null;
  active_order_number?: string | null;
  order_type?: 'RPO' | 'PIO' | null;
  current_lu_id?: string | null;
  current_lu_barcode?: string | null;
  progress_completed: number;
  progress_total: number;
  progress_pct: number;
  processing_time_per_unit_s?: number | null;
  staging_countdown_s?: number | null;
  order_details?: Record<string, unknown> | null;
}

export interface ZoneQueueSummary {
  corridor_id: string;
  direction: string;
  queued_count: number;
  active_transit_count: number;
  flow_rate_lus_per_min: number;
  queued_lus: QueuedLU[];
}

export interface ZoneDetailQueryOptions {
  stateId?: string;
  simTime?: number;
  limit?: number;
  offset?: number;
  search?: string;
  luType?: string;
  skuFilter?: string;
  skuLimit?: number;
  skuOffset?: number;
  skuSearch?: string;
}

export interface ZoneDetailResponse {
  profile_id: string;
  state_id: string;
  sim_time: number;
  sim_time_formatted: string;
  zone_id: string;
  zone_name: string;
  metrics: Record<string, unknown>;
  sku_breakdown: SKUBreakdownItem[];
  stationary_lus: StationaryLUSummary[];
  total_lus_count: number;
  filtered_lus_count?: number | null;
  has_more_lus?: boolean;
  total_skus_count?: number | null;
  filtered_skus_count?: number | null;
  has_more_skus?: boolean;
  is_paginated?: boolean;
  stations: ZoneStationDetail[];
  inbound_queues: ZoneQueueSummary[];
  outbound_queues: ZoneQueueSummary[];
  extra: Record<string, unknown>;
}

export interface OrderTimelineStage {
  stage: OrderLifecycleStage;
  status: OrderStageStatus;
  start_sim_time?: number | null;
  end_sim_time?: number | null;
  duration_s?: number | null;
  instance_id?: string | null;
  label?: string | null;
  entity_id?: string | null;
  entity_code?: string | null;
}

export interface OrderTimelineItem {
  pio_id: string;
  pio_number: string;
  status: OrderStatus;
  lifecycle_stage: OrderLifecycleStage;
  total_cases_required: number;
  total_cases_picked: number;
  sku_count: number;
  target_station_code?: string | null;
  created_sim_time: number;
  planned_start_time: number;
  planned_finish_time: number;
  latest_finish_time: number;
  actual_start_time?: number | null;
  actual_finish_time?: number | null;
  repacking_start_time?: number | null;
  repacking_end_time?: number | null;
  picking_start_time?: number | null;
  picking_end_time?: number | null;
  shipped_sim_time?: number | null;
  is_on_time?: boolean | null;
  linked_rpo_count: number;
  stages: OrderTimelineStage[];
}

export interface OrderTimelineResponse {
  profile_id: string;
  state_id: string;
  current_sim_time: number;
  total_orders: number;
  filtered_orders_count: number;
  counts_by_stage: Record<string, number>;
  orders: OrderTimelineItem[];
}

// =============================================================================
// WebSocket Wire Frames
// =============================================================================

export interface WSClientCommand {
  action: 'set_speed' | 'pause' | 'resume' | 'start' | 'step' | 'scrub' | 'live';
  speed?: number;
  step_seconds?: number;
  sim_time?: number;
}

export interface WSErrorFrame {
  type: 'error';
  message: string;
}

export type WSMessageInbound = WarehouseSnapshotPayload | WSErrorFrame;

// =============================================================================
// Section 5.1 Repacking Optimization YAML Export
// =============================================================================

export type DemandTimeBasis =
  | 'planned_start_time'
  | 'latest_finish_time'
  | 'planned_finish_time';

export interface RepackingExportOptions {
  stateId?: string;
  simTime?: number;
  tBucketDuration?: number;
  tMax?: number;
  safetyLimitSLim?: number;
  maxStationSpreadZDelta?: number;
  solverStrategy?: string;
  timeLimitSeconds?: number;
  runId?: string;
  objectiveWeights?: number[];
  w1?: number;
  w2?: number;
  w3?: number;
  w4?: number;
  alpha1NormalPenalty?: number;
  alpha2SafetyPenalty?: number;
  strictDeadlineMode?: boolean;
  demandTimeBasis?: DemandTimeBasis;
  includeDerivedFields?: boolean;
  onlyActiveItems?: boolean;
}

export interface RepackingExportResult {
  yamlContent: string;
  filename: string;
}
