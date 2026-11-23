"""Unit tests for backend Pydantic schemas, validation rules, and JSON serialization."""

from datetime import datetime, timezone
from uuid import uuid4

import pytest
from pydantic import ValidationError

import warehouse_sim.backend.schemas as backend_schemas
from warehouse_sim.backend.schemas import (
    AvailableCatalogItemSchema,
    BranchAtTimeRequest,
    BranchCheckpointRequest,
    BranchStateResponse,
    CheckpointResponse,
    CheckpointSummaryDTO,
    CorridorTelemetry,
    CreateCheckpointRequest,
    EntityInspectorDetail,
    ExactOrderLineSchema,
    ExactOrderSpecSchema,
    ExtendedSimulationStatistics,
    GenerateOrdersRequest,
    GenerateOrdersResponse,
    HighBayZoneState,
    InTransitLU,
    LoadProfileRequest,
    PIOConfigResponse,
    ProfileWithStatesDTO,
    QueuedLU,
    SavedStateItem,
    SCPReserveZoneState,
    ShippingBufferZoneState,
    SimulationControlRequest,
    SimulationRunStatus,
    SimulationStatisticsResponse,
    SKUBreakdownItem,
    StateSummaryDTO,
    StationaryLUSummary,
    StationCardState,
    TargetCubatureSummarySchema,
    TimelineEventMarker,
    TimelinePoint,
    TimelineResponse,
    UpdatePIOConfigRequest,
    WarehouseMetricsSnapshot,
    WarehouseSnapshotPayload,
    WSClientCommand,
    StationVisualStatus,
    ZoneDetailResponse,
    ZoneQueueSummary,
    ZoneStationDetail,
    OrderTimelineStage,
    OrderTimelineItem,
    OrderTimelineResponse,
)
from warehouse_sim.src.config_schema import (
    ExactOrderLineSpec,
    ExactOrderSpec,
    PIOGeneratorConfig,
)
from warehouse_sim.src.models import OrderStatus
from warehouse_sim.src.services.sim_service import (
    AvailableCatalogItemDTO,
    PIOConfigSnapshot,
    TargetCubatureSummaryDTO,
)


def _make_dummy_snapshot() -> WarehouseSnapshotPayload:
    return WarehouseSnapshotPayload(
        profile_id="default_warehouse",
        profile_name="default_warehouse",
        state_id=uuid4(),
        state_name="default_warehouse_init",
        mode="LIVE",
        run_status=SimulationRunStatus.PAUSED,
        sim_time=0.0,
        sim_time_formatted="00:00:00",
        speed_multiplier=1.0,
        high_speed_aggregation_active=False,
        high_bay_zone=HighBayZoneState(
            zone_id="ZONE_1_HIGH_BAY",
            total_pallets=10,
            full_pallets_count=8,
            partial_pallets_count=2,
            total_cases=400,
            sku_breakdown=[],
            sample_lus=[],
        ),
        repacking_stations=[],
        scp_reserve_zone=SCPReserveZoneState(
            zone_id="ZONE_3_SCP_RESERVE",
            current_trays=20,
            inbound_reserved_trays=2,
            max_trays=200,
            utilization_pct=10.0,
            hours_of_supply=4.5,
            target_hours_of_supply=8.0,
            health_level="EMERALD",
            sku_tray_counts={},
            sample_trays=[],
        ),
        picking_stations=[],
        shipping_buffer_zone=ShippingBufferZoneState(
            zone_id="ZONE_5_SHIPPING_BUFFER",
            completed_pallets_count=5,
            total_cases_shipped=100,
            on_time_pct=100.0,
            outbound_pallets=[],
        ),
        corridors={},
    )


class TestLoadProfileRequest:
    def test_valid_profile_request(self):
        req = LoadProfileRequest(profile_name="default_warehouse")
        assert req.profile_name == "default_warehouse"
        assert req.yaml_path is None
        assert req.state_id is None

        data = req.model_dump()
        assert data["profile_name"] == "default_warehouse"

    def test_with_all_fields(self):
        sid = uuid4()
        req = LoadProfileRequest(
            profile_name="high_throughput_warehouse",
            yaml_path="config/high_throughput_warehouse.yaml",
            state_id=sid,
            new_state_name="my_state_run",
        )
        assert req.state_id == sid
        assert req.new_state_name == "my_state_run"

    def test_missing_required_profile_name(self):
        with pytest.raises(ValidationError):
            LoadProfileRequest.model_validate({})


class TestSimulationControlRequest:
    @pytest.mark.parametrize(
        "action",
        [
            "start",
            "pause",
            "resume",
            "step",
            "save_state",
            "set_speed",
            "rewind",
            "restart",
        ],
    )
    def test_valid_actions(self, action):
        req = SimulationControlRequest(action=action)
        assert req.action == action

    def test_invalid_action_rejected(self):
        with pytest.raises(ValidationError):
            SimulationControlRequest(action="invalid_action")  # type: ignore

    def test_control_parameters(self):
        req = SimulationControlRequest(
            action="set_speed",
            speed=50.0,
            step_seconds=10.0,
            checkpoint_name="manual_1",
            target_sim_time=120.0,
        )
        assert req.speed == 50.0
        assert req.checkpoint_name == "manual_1"
        assert req.target_sim_time == 120.0


class TestGenerateOrdersRequestResponse:
    def test_default_request(self):
        req = GenerateOrdersRequest()
        assert req.count == 5
        assert req.avg_items_needed is None
        assert req.simultaneous_items_picked is None
        assert req.avg_cases_per_item is None

    def test_request_constraints(self):
        with pytest.raises(ValidationError):
            GenerateOrdersRequest(count=0)

        with pytest.raises(ValidationError):
            GenerateOrdersRequest(avg_items_needed=0.0)

        with pytest.raises(ValidationError):
            GenerateOrdersRequest(simultaneous_items_picked=0)

        with pytest.raises(ValidationError):
            GenerateOrdersRequest(avg_cases_per_item=-1.0)

    def test_generate_orders_response_serialization(self):
        snapshot = _make_dummy_snapshot()
        resp = GenerateOrdersResponse(
            generated_count=2,
            pio_numbers=["PIO-001", "PIO-002"],
            snapshot=snapshot,
        )
        json_str = resp.model_dump_json()
        assert "PIO-001" in json_str
        assert "default_warehouse" in json_str

        deserialized = GenerateOrdersResponse.model_validate_json(json_str)
        assert deserialized.generated_count == 2
        assert deserialized.pio_numbers == ["PIO-001", "PIO-002"]


class TestSavedStateAndProfileDTO:
    def test_saved_state_and_profile_dto(self):
        sid = uuid4()
        now = datetime.now(timezone.utc)
        item = SavedStateItem(
            state_id=sid,
            state_name="run_1",
            sim_time=123.45,
            status=SimulationRunStatus.PAUSED,
            created_at=now,
            updated_at=now,
            checkpoints=[
                CheckpointSummaryDTO(
                    checkpoint_id=uuid4(),
                    active_state_id=sid,
                    snapshot_state_id=uuid4(),
                    checkpoint_name="GENESIS",
                    checkpoint_type="GENESIS",
                    sim_time=0.0,
                    event_seq_at_snapshot=0,
                    state_digest="dummy_digest",
                    created_at=now,
                )
            ],
        )
        dto = ProfileWithStatesDTO(
            profile_name="default_warehouse",
            config_yaml="dummy: yaml",
            saved_states=[item],
        )

        assert len(dto.saved_states) == 1
        assert dto.saved_states[0].state_id == sid
        assert len(dto.saved_states[0].checkpoints) == 1

        json_repr = dto.model_dump_json()
        assert str(sid) in json_repr
        assert "GENESIS" in json_repr


class TestWSClientCommand:
    @pytest.mark.parametrize(
        "action", ["set_speed", "pause", "resume", "start", "step", "scrub"]
    )
    def test_valid_ws_actions(self, action):
        cmd = WSClientCommand(action=action)
        assert cmd.action == action

    def test_invalid_ws_action(self):
        with pytest.raises(ValidationError):
            WSClientCommand(action="invalid_cmd")  # type: ignore

    def test_ws_payload_fields(self):
        cmd = WSClientCommand(action="scrub", sim_time=250.5, speed=2.0, step_seconds=5.0)
        assert cmd.sim_time == 250.5
        assert cmd.speed == 2.0


class TestEntityInspectorDetail:
    @pytest.mark.parametrize("entity_type", ["LU", "STATION", "ZONE", "RPO", "PIO", "TPO"])
    def test_valid_entity_types(self, entity_type):
        detail = EntityInspectorDetail(
            entity_id="LU-001",
            entity_type=entity_type,
            name="Pallet #1",
            status="STORED",
            general_info={"weight_kg": 420.0},
        )
        assert detail.entity_type == entity_type
        assert detail.general_info["weight_kg"] == 420.0

    def test_invalid_entity_type(self):
        with pytest.raises(ValidationError):
            EntityInspectorDetail(
                entity_id="E-1",
                entity_type="INVALID_TYPE",  # type: ignore
                name="Unknown",
            )

    def test_full_detail_serialization(self):
        detail = EntityInspectorDetail(
            entity_id="LU-PALLET-99",
            entity_type="LU",
            name="Pallet 99",
            status="IN_TRANSIT",
            general_info={"carrier_type": "PALLET", "total_cases": 40},
            packaging_version={"pkv_code": "PKV-01", "width_mm": 800, "length_mm": 1200},
            cubature={"max_weight_kg": 1000.0, "current_weight_kg": 450.0},
            order_lineage={"tpo_id": "TPO-123", "target_station": "ST-01"},
            items=[{"item_id": "SKU-A", "case_count": 20}],
            raw_data={"db_id": 99},
        )
        json_str = detail.model_dump_json()
        assert "LU-PALLET-99" in json_str
        assert "PKV-01" in json_str

        loaded = EntityInspectorDetail.model_validate_json(json_str)
        assert loaded.entity_id == "LU-PALLET-99"
        assert loaded.packaging_version is not None
        assert loaded.packaging_version["width_mm"] == 800


class TestCorridorTelemetryAndQueuedLU:
    """Tests for CorridorTelemetry parallel lane fields and QueuedLU schemas."""

    def test_corridor_telemetry_defaults_backwards_compatible(self):
        """Instantiating CorridorTelemetry without new fields defaults to None/0/[] preserving compatibility."""
        ct = CorridorTelemetry(
            corridor_id="CORRIDOR_B",
            source_zone="ZONE_2_REPACKING",
            target_zone="ZONE_3_SCP_RESERVE",
            direction="UNIDIRECTIONAL",
            loading_aid_type="TRAY",
            active_transit_count=2,
            flow_rate_lus_per_min=10.0,
            high_speed_aggregated_mode=False,
            in_transit_lus=[],
        )
        assert ct.lane_count is None
        assert ct.queued_count == 0
        assert ct.queued_lus == []

    def test_corridor_telemetry_explicit_lanes_and_queues(self):
        """CorridorTelemetry accepts explicit lane_count, queued_count, and queued_lus and serializes correctly."""
        tpo_id = uuid4()
        queued_item = QueuedLU(
            tpo_id=tpo_id,
            tpo_number="TPO-000001",
            related_order_number="RPO-000001",
            loading_aid_type="TRAY",
            item_number="ITEM-01",
            quantity_cases=12,
            source_zone="ZONE_2_REPACKING",
            target_zone="ZONE_3_SCP_RESERVE",
            priority=20,
            release_time=15.5,
        )
        ct = CorridorTelemetry(
            corridor_id="CORRIDOR_B",
            source_zone="ZONE_2_REPACKING",
            target_zone="ZONE_3_SCP_RESERVE",
            direction="UNIDIRECTIONAL",
            loading_aid_type="TRAY",
            active_transit_count=1,
            flow_rate_lus_per_min=5.0,
            high_speed_aggregated_mode=False,
            in_transit_lus=[],
            lane_count=3,
            queued_count=1,
            queued_lus=[queued_item],
        )
        assert ct.lane_count == 3
        assert ct.queued_count == 1
        assert len(ct.queued_lus) == 1
        assert ct.queued_lus[0].tpo_number == "TPO-000001"

        # Round-trip JSON serialization
        json_data = ct.model_dump_json()
        loaded = CorridorTelemetry.model_validate_json(json_data)
        assert loaded.lane_count == 3
        assert loaded.queued_count == 1
        assert len(loaded.queued_lus) == 1
        assert loaded.queued_lus[0].tpo_id == tpo_id
        assert loaded.queued_lus[0].related_order_number == "RPO-000001"

    def test_corridor_telemetry_validation_constraints(self):
        """lane_count must be >= 1 and queued_count must be >= 0."""
        with pytest.raises(ValidationError):
            CorridorTelemetry(
                corridor_id="CORRIDOR_B",
                source_zone="ZONE_2_REPACKING",
                target_zone="ZONE_3_SCP_RESERVE",
                direction="UNIDIRECTIONAL",
                loading_aid_type="TRAY",
                active_transit_count=0,
                flow_rate_lus_per_min=0.0,
                high_speed_aggregated_mode=False,
                in_transit_lus=[],
                lane_count=0,  # ge=1 violated
            )

        with pytest.raises(ValidationError):
            CorridorTelemetry(
                corridor_id="CORRIDOR_B",
                source_zone="ZONE_2_REPACKING",
                target_zone="ZONE_3_SCP_RESERVE",
                direction="UNIDIRECTIONAL",
                loading_aid_type="TRAY",
                active_transit_count=0,
                flow_rate_lus_per_min=0.0,
                high_speed_aggregated_mode=False,
                in_transit_lus=[],
                queued_count=-1,  # ge=0 violated
            )

    def test_queued_lu_validation_and_json_schema(self):
        """QueuedLU validates literal aid type, generates complete JSON schema, and round-trips."""
        schema = QueuedLU.model_json_schema()
        assert "tpo_id" in schema["properties"]
        assert "loading_aid_type" in schema["properties"]
        assert "lane_count" not in schema["properties"]

        qlu = QueuedLU(
            tpo_id=uuid4(),
            tpo_number="TPO-100",
            related_order_number=None,
            loading_aid_type="PALLET",
            item_number="SKU-99",
            quantity_cases=50,
            source_zone="ZONE_1_HIGH_BAY",
            target_zone="ZONE_2_REPACKING",
            priority=50,
            release_time=0.0,
        )
        assert qlu.loading_aid_type == "PALLET"
        assert qlu.related_order_number is None

        # Invalid loading aid type
        with pytest.raises(ValidationError):
            QueuedLU(
                tpo_id=uuid4(),
                tpo_number="TPO-100",
                loading_aid_type="BOX",  # type: ignore
                item_number="SKU-99",
                quantity_cases=50,
                source_zone="ZONE_1_HIGH_BAY",
                target_zone="ZONE_2_REPACKING",
                priority=50,
                release_time=0.0,
            )


def test_reexports_availability():
    """Verify all re-exported symbols are directly importable from backend.schemas."""
    assert WarehouseSnapshotPayload is not None
    assert StationCardState is not None
    assert HighBayZoneState is not None
    assert SCPReserveZoneState is not None
    assert ShippingBufferZoneState is not None
    assert CorridorTelemetry is not None
    assert InTransitLU is not None
    assert QueuedLU is not None
    assert TimelinePoint is not None
    assert TimelineEventMarker is not None
    assert TimelineResponse is not None
    assert SKUBreakdownItem is not None
    assert StationaryLUSummary is not None
    assert WarehouseMetricsSnapshot is not None
    assert ZoneStationDetail is not None
    assert ZoneQueueSummary is not None
    assert ZoneDetailResponse is not None
    assert StationVisualStatus is not None
    assert OrderTimelineStage is not None
    assert OrderTimelineItem is not None
    assert OrderTimelineResponse is not None
    assert ExtendedSimulationStatistics is not None
    assert CreateCheckpointRequest is not None
    assert CheckpointResponse is not None
    assert BranchCheckpointRequest is not None
    assert BranchAtTimeRequest is not None
    assert BranchStateResponse is not None
    assert SimulationStatisticsResponse is not None

    expected_phase2_exports = {
        "ExtendedSimulationStatistics",
        "CreateCheckpointRequest",
        "CheckpointResponse",
        "BranchCheckpointRequest",
        "BranchAtTimeRequest",
        "BranchStateResponse",
        "SimulationStatisticsResponse",
    }
    assert expected_phase2_exports.issubset(set(backend_schemas.__all__))


class TestZoneDetailSchemas:
    def test_zone_station_detail_valid(self):
        sid = uuid4()
        oid = uuid4()
        st = ZoneStationDetail(
            station_id=sid,
            station_code="RS-01",
            station_type="REPACKING",
            operator_type="ROBOT",
            status=StationVisualStatus.REPACKING,
            is_busy=True,
            active_order_id=oid,
            active_order_number="RPO-0001",
            order_type="RPO",
            current_lu_id=None,
            current_lu_barcode=None,
            progress_completed=2,
            progress_total=4,
            progress_pct=50.0,
            processing_time_per_unit_s=15.0,
            staging_countdown_s=120.0,
            order_details={"layers_to_repack": 4, "layers_completed": 2},
        )
        assert st.station_code == "RS-01"
        assert st.status == StationVisualStatus.REPACKING
        assert st.is_busy is True
        assert st.order_type == "RPO"
        assert st.order_details["layers_completed"] == 2
        dumped = st.model_dump()
        assert dumped["station_type"] == "REPACKING"

    def test_zone_queue_summary_valid(self):
        q = ZoneQueueSummary(
            corridor_id="CORRIDOR_A",
            direction="ZONE_1 -> ZONE_2",
            queued_count=5,
            active_transit_count=2,
            flow_rate_lus_per_min=12.5,
            queued_lus=[],
        )
        assert q.corridor_id == "CORRIDOR_A"
        assert q.direction == "ZONE_1 -> ZONE_2"
        assert q.queued_count == 5
        assert q.active_transit_count == 2
        assert q.flow_rate_lus_per_min == 12.5

    def test_zone_detail_response_valid(self):
        sid = uuid4()
        resp = ZoneDetailResponse(
            profile_id="default_warehouse",
            state_id=sid,
            sim_time=45.0,
            sim_time_formatted="00:00:45",
            zone_id="ZONE_1_HIGH_BAY",
            zone_name="High Bay Pallet Reserve",
            metrics={"total_pallets": 100, "total_cases": 5000},
            sku_breakdown=[],
            stationary_lus=[],
            total_lus_count=0,
            stations=[],
            inbound_queues=[],
            outbound_queues=[],
            extra={},
        )
        assert resp.zone_id == "ZONE_1_HIGH_BAY"
        assert resp.zone_name == "High Bay Pallet Reserve"
        assert resp.metrics["total_pallets"] == 100
        assert resp.sim_time == 45.0
        json_data = resp.model_dump_json()
        assert "ZONE_1_HIGH_BAY" in json_data


class TestOrderTimelineSchemas:
    def test_order_timeline_stage_valid(self):
        st = OrderTimelineStage(
            stage="REPACKING",
            status="COMPLETED",
            start_sim_time=10.0,
            end_sim_time=35.5,
            duration_s=25.5,
        )
        assert st.stage == "REPACKING"
        assert st.status == "COMPLETED"
        assert st.start_sim_time == 10.0
        assert st.end_sim_time == 35.5
        assert st.duration_s == 25.5
        dumped = st.model_dump()
        assert dumped["stage"] == "REPACKING"

    def test_order_timeline_stage_defaults(self):
        st = OrderTimelineStage(stage="PLANNED", status="PENDING")
        assert st.start_sim_time is None
        assert st.end_sim_time is None
        assert st.duration_s is None
        assert st.instance_id is None
        assert st.label is None
        assert st.entity_id is None
        assert st.entity_code is None

    def test_order_timeline_stage_with_instance_metadata(self):
        entity_uuid = uuid4()
        st = OrderTimelineStage(
            stage="REPACKING",
            status="ACTIVE",
            start_sim_time=12.0,
            end_sim_time=45.0,
            duration_s=33.0,
            instance_id="RPO-0001",
            label="RPO-0001 · RS-01",
            entity_id=entity_uuid,
            entity_code="RPO-0001",
        )
        dumped = st.model_dump()
        assert dumped["instance_id"] == "RPO-0001"
        assert dumped["label"] == "RPO-0001 · RS-01"
        assert dumped["entity_id"] == entity_uuid
        assert dumped["entity_code"] == "RPO-0001"
        json_data = st.model_dump_json()
        assert "RPO-0001" in json_data
        assert str(entity_uuid) in json_data

    def test_order_timeline_item_valid(self):
        pio_id = uuid4()
        item = OrderTimelineItem(
            pio_id=pio_id,
            pio_number="PIO-0001",
            status=OrderStatus.RELEASED,
            lifecycle_stage="REPACKING",
            total_cases_required=10,
            total_cases_picked=0,
            sku_count=2,
            target_station_code="PS-01",
            created_sim_time=0.0,
            planned_start_time=60.0,
            planned_finish_time=120.0,
            latest_finish_time=180.0,
            actual_start_time=None,
            actual_finish_time=None,
            repacking_start_time=60.0,
            repacking_end_time=None,
            picking_start_time=None,
            picking_end_time=None,
            shipped_sim_time=None,
            is_on_time=True,
            linked_rpo_count=1,
            stages=[
                OrderTimelineStage(
                    stage="PLANNED",
                    status="COMPLETED",
                    start_sim_time=0.0,
                    end_sim_time=60.0,
                    duration_s=60.0,
                ),
                OrderTimelineStage(
                    stage="REPACKING",
                    status="ACTIVE",
                    start_sim_time=60.0,
                    end_sim_time=None,
                    duration_s=None,
                ),
            ],
        )
        assert item.pio_number == "PIO-0001"
        assert item.lifecycle_stage == "REPACKING"
        assert len(item.stages) == 2
        assert item.linked_rpo_count == 1
        data = item.model_dump()
        assert data["status"] == "RELEASED"

    def test_order_timeline_response_valid(self):
        sid = uuid4()
        resp = OrderTimelineResponse(
            profile_id="default_warehouse",
            state_id=sid,
            current_sim_time=75.0,
            total_orders=1,
            filtered_orders_count=1,
            counts_by_stage={"PLANNED": 0, "REPACKING": 1, "PICKING": 0, "SHIPPING": 0, "SHIPPED": 0, "BLOCKED": 0},
            orders=[],
        )
        assert resp.total_orders == 1
        assert resp.counts_by_stage["REPACKING"] == 1
        json_data = resp.model_dump_json()
        assert "default_warehouse" in json_data


class TestExactOrderSchemas:
    def test_exact_order_line_trims_whitespace_and_rejects_invalid(self):
        line = ExactOrderLineSchema(item_number="  SKU-1001 \t ", cases_needed=3)
        assert line.item_number == "SKU-1001"
        assert line.cases_needed == 3

        with pytest.raises(ValidationError):
            ExactOrderLineSchema(item_number="", cases_needed=1)

        with pytest.raises(ValidationError):
            ExactOrderLineSchema(item_number="   \n\t  ", cases_needed=2)

        with pytest.raises(ValidationError):
            ExactOrderLineSchema(item_number="SKU-1001", cases_needed=0)

        with pytest.raises(ValidationError):
            ExactOrderLineSchema(item_number="SKU-1001", cases_needed=-4)

    def test_exact_order_spec_validation_and_round_trip(self):
        with pytest.raises(ValidationError):
            ExactOrderSpecSchema(lines=[])

        with pytest.raises(ValidationError):
            ExactOrderSpecSchema(
                lines=[ExactOrderLineSchema(item_number="SKU-1001", cases_needed=1)],
                simultaneous_items_picked=0,
            )

        with pytest.raises(ValidationError):
            ExactOrderSpecSchema(
                lines=[ExactOrderLineSchema(item_number="SKU-1001", cases_needed=1)],
                planned_start_lead_time_s=-0.1,
            )

        with pytest.raises(ValidationError):
            ExactOrderSpecSchema(
                lines=[ExactOrderLineSchema(item_number="SKU-1001", cases_needed=1)],
                staging_slack_time_s=0.0,
            )

        schema = ExactOrderSpecSchema(
            lines=[
                ExactOrderLineSchema(item_number=" SKU-1001 ", cases_needed=3),
                ExactOrderLineSchema(item_number="SKU-3002", cases_needed=2),
            ],
            simultaneous_items_picked=2,
            planned_start_lead_time_s=0.0,
            staging_slack_time_s=0.5,
        )
        core_spec = schema.to_core_spec()
        assert isinstance(core_spec, ExactOrderSpec)
        assert isinstance(core_spec.lines[0], ExactOrderLineSpec)
        assert core_spec.lines[0].item_number == "SKU-1001"
        assert core_spec.lines[1].cases_needed == 2
        assert core_spec.simultaneous_items_picked == 2
        assert core_spec.planned_start_lead_time_s == 0.0
        assert core_spec.staging_slack_time_s == 0.5

        round_tripped = ExactOrderSpecSchema.from_core_spec(core_spec)
        assert round_tripped == schema

        minimal_core = ExactOrderSpec(
            lines=[ExactOrderLineSpec(item_number="SKU-2001", cases_needed=4)]
        )
        minimal_schema = ExactOrderSpecSchema.from_core_spec(minimal_core)
        assert minimal_schema.simultaneous_items_picked is None
        assert minimal_schema.planned_start_lead_time_s is None
        assert minimal_schema.staging_slack_time_s is None
        assert minimal_schema.to_core_spec() == minimal_core


class TestPIOConfigSchemas:
    def test_update_pio_config_partial_and_exclude_unset(self):
        partial = UpdatePIOConfigRequest.model_validate({"auto_generate_pios": False})
        dumped_partial = partial.model_dump(exclude_unset=True)
        assert dumped_partial == {"auto_generate_pios": False}
        assert "auto_wave_batch_size" not in dumped_partial

        explicit_null_batch = UpdatePIOConfigRequest.model_validate(
            {"auto_wave_batch_size": None, "reset_exact_wave_cursor": None}
        )
        dumped_null = explicit_null_batch.model_dump(exclude_unset=True)
        assert dumped_null == {
            "auto_wave_batch_size": None,
            "reset_exact_wave_cursor": None,
        }

    @pytest.mark.parametrize(
        "bad_payload",
        [
            {"order_arrival_interval_s": None},
            {"auto_generate_pios": None},
            {"auto_mode": None},
            {"strategy_name": None},
            {"exact_orders": None},
            {"exact_wave_queue": None},
            {"reschedule_pending_wave": None},
            {"exact_wave_queue": [[]]},
            {
                "exact_wave_queue": [
                    [{"lines": [{"item_number": "SKU-1001", "cases_needed": 1}]}],
                    [],
                ]
            },
            {"order_arrival_interval_s": 0.0},
            {"order_arrival_interval_s": -15.0},
            {"staging_slack_time_s": 0.0},
            {"staging_slack_time_s": -5.0},
            {"auto_wave_batch_size": 0},
            {"avg_items_needed_per_order": 0.0},
            {"avg_cases_per_item": -1.0},
            {"simultaneous_items_picked": 0},
            {"planned_start_lead_time_s": -1.0},
        ],
    )
    def test_update_pio_config_rejects_invalid_values(self, bad_payload):
        with pytest.raises(ValidationError):
            UpdatePIOConfigRequest.model_validate(bad_payload)

    def test_update_pio_config_empty_wave_queue_allowed_and_bounds_accepted(self):
        req = UpdatePIOConfigRequest.model_validate(
            {
                "exact_wave_queue": [],
                "planned_start_lead_time_s": 0.0,
                "order_arrival_interval_s": 0.5,
                "staging_slack_time_s": 1.0,
                "auto_wave_batch_size": 1,
            }
        )
        assert req.exact_wave_queue == []
        assert req.planned_start_lead_time_s == 0.0
        assert req.auto_wave_batch_size == 1

    def test_pio_config_response_json_round_trip_and_from_dto(self):
        snapshot = _make_dummy_snapshot()
        core_order_1 = ExactOrderSpec(
            lines=[
                ExactOrderLineSpec(item_number="SKU-1001", cases_needed=3),
                ExactOrderLineSpec(item_number="SKU-3002", cases_needed=2),
            ],
            simultaneous_items_picked=2,
            planned_start_lead_time_s=90.0,
            staging_slack_time_s=300.0,
        )
        core_order_2 = ExactOrderSpec(
            lines=[ExactOrderLineSpec(item_number="SKU-1002", cases_needed=5)],
        )
        dto = PIOConfigSnapshot(
            state_id=snapshot.state_id,
            profile_name="default_warehouse",
            sim_time=45.0,
            pio_config=PIOGeneratorConfig(
                auto_generate_pios=True,
                auto_mode="exact_queue",
                auto_wave_batch_size=3,
                order_arrival_interval_s=120.0,
                strategy_name="statistical_multi_sku",
                avg_items_needed_per_order=4.0,
                sku_count_distribution="POISSON",
                avg_cases_per_item=3.0,
                cases_per_item_distribution="POISSON",
                simultaneous_items_picked=2,
                planned_start_lead_time_s=600.0,
                staging_slack_time_s=1800.0,
                target_outbound_cubature="CUB-EURO-PALLET-STD",
                random_seed=42,
                custom_options={"note": "v5"},
                exact_orders=[core_order_1],
                exact_wave_queue=[[core_order_1], [core_order_2]],
                queue_exhausted_behavior="stop",
            ),
            exact_wave_cursor=1,
            remaining_exact_waves=1,
            next_wave_sim_time=165.0,
            target_cubature=TargetCubatureSummaryDTO(
                name="CUB-EURO-PALLET-STD",
                loading_aid_code="PALLET-EURO",
                max_load_volume_m3=1.75,
                max_weight_kg=1000.0,
            ),
            available_items=[
                AvailableCatalogItemDTO(
                    item_number="SKU-1001",
                    name="Premium Olive Oil 1L (12pk)",
                    abc_class="A",
                    weight_kg_per_case=12.5,
                    default_pkv_code="PKV-1001-A",
                    cases_per_layer=8,
                    layers_per_pallet=5,
                    case_volume_m3=0.027664,
                )
            ],
        )

        resp = PIOConfigResponse.from_dto(
            profile_id="default_warehouse",
            dto=dto,
            snapshot=snapshot,
        )
        assert isinstance(resp.target_cubature, TargetCubatureSummarySchema)
        assert isinstance(resp.available_items[0], AvailableCatalogItemSchema)
        assert resp.exact_wave_cursor == 1
        assert resp.remaining_exact_waves == 1
        assert resp.next_wave_sim_time == 165.0
        assert resp.exact_orders[0].simultaneous_items_picked == 2
        assert len(resp.exact_wave_queue) == 2
        assert resp.snapshot is not None
        assert resp.picking_station_count is None
        assert resp.fastest_picking_case_time_s is None
        assert resp.picking_reserve_to_station_transit_s is None

        json_str = resp.model_dump_json()
        loaded = PIOConfigResponse.model_validate_json(json_str)
        assert loaded == resp

        resp_without_snapshot = PIOConfigResponse.from_dto(
            profile_id="default_warehouse",
            dto=dto,
        )
        assert resp_without_snapshot.snapshot is None
        loaded_no_snap = PIOConfigResponse.model_validate_json(
            resp_without_snapshot.model_dump_json()
        )
        assert loaded_no_snap == resp_without_snapshot

    def test_pio_config_response_timing_and_station_metadata_round_trip(self):
        snapshot = _make_dummy_snapshot()
        dto = PIOConfigSnapshot(
            state_id=snapshot.state_id,
            profile_name="default_warehouse",
            sim_time=0.0,
            pio_config=PIOGeneratorConfig(avg_items_needed_per_order=4.0),
            exact_wave_cursor=0,
            remaining_exact_waves=0,
            next_wave_sim_time=None,
            target_cubature=TargetCubatureSummaryDTO(
                name="CUB-EURO-PALLET-STD",
                loading_aid_code="PALLET-EURO",
                max_load_volume_m3=1.75,
                max_weight_kg=1000.0,
            ),
            picking_station_count=2,
            fastest_picking_case_time_s=8.0,
            picking_reserve_to_station_transit_s=20.0,
        )
        resp = PIOConfigResponse.from_dto(profile_id="default_warehouse", dto=dto)
        assert resp.picking_station_count == 2
        assert resp.fastest_picking_case_time_s == pytest.approx(8.0)
        assert resp.picking_reserve_to_station_transit_s == pytest.approx(20.0)

        loaded = PIOConfigResponse.model_validate_json(resp.model_dump_json())
        assert loaded == resp
        assert loaded.picking_station_count == 2
        assert loaded.fastest_picking_case_time_s == pytest.approx(8.0)
        assert loaded.picking_reserve_to_station_transit_s == pytest.approx(20.0)


class TestExtendedGenerateOrdersRequest:
    def test_empty_dict_and_legacy_payload_backward_compatible(self):
        empty_req = GenerateOrdersRequest.model_validate({})
        assert empty_req.count == 5
        assert empty_req.mode is None
        assert empty_req.exact_orders is None
        assert empty_req.max_concurrent_orders is None
        assert empty_req.stagger_gap_s is None

        legacy_req = GenerateOrdersRequest.model_validate(
            {
                "count": 3,
                "avg_items_needed": 2.5,
                "simultaneous_items_picked": 1,
                "avg_cases_per_item": 4.0,
            }
        )
        assert legacy_req.count == 3
        assert legacy_req.avg_items_needed == 2.5
        assert legacy_req.simultaneous_items_picked == 1
        assert legacy_req.avg_cases_per_item == 4.0
        assert legacy_req.max_concurrent_orders is None
        assert legacy_req.stagger_gap_s is None

    def test_valid_statistical_overrides(self):
        req = GenerateOrdersRequest(
            count=2,
            mode="statistical",
            strategy_name="abc_velocity_weighted",
            sku_count_distribution="FIXED",
            cases_per_item_distribution="FIXED",
            planned_start_lead_time_s=0.0,
            staging_slack_time_s=300.0,
        )
        assert req.mode == "statistical"
        assert req.strategy_name == "abc_velocity_weighted"
        assert req.sku_count_distribution == "FIXED"
        assert req.cases_per_item_distribution == "FIXED"
        assert req.planned_start_lead_time_s == 0.0
        assert req.staging_slack_time_s == 300.0

    def test_valid_exact_mode_with_exact_orders(self):
        req = GenerateOrdersRequest.model_validate(
            {
                "mode": "exact",
                "exact_orders": [
                    {
                        "lines": [
                            {"item_number": "SKU-1001", "cases_needed": 3},
                            {"item_number": "SKU-3002", "cases_needed": 2},
                        ],
                        "simultaneous_items_picked": 2,
                        "planned_start_lead_time_s": 100.0,
                        "staging_slack_time_s": 500.0,
                    }
                ],
            }
        )
        assert req.mode == "exact"
        assert req.exact_orders is not None
        assert len(req.exact_orders) == 1
        assert req.exact_orders[0].simultaneous_items_picked == 2

    @pytest.mark.parametrize(
        "invalid_payload",
        [
            {"mode": "exact"},
            {"mode": "exact", "exact_orders": None},
            {"mode": "exact", "exact_orders": []},
            {"exact_orders": []},
            {
                "mode": "statistical",
                "exact_orders": [
                    {"lines": [{"item_number": "SKU-1001", "cases_needed": 1}]}
                ],
            },
            {"planned_start_lead_time_s": -0.1},
            {"staging_slack_time_s": 0.0},
            {"sku_count_distribution": "UNIFORM"},
            {"cases_per_item_distribution": "INVALID"},
        ],
    )
    def test_invalid_mode_or_exact_orders_rejected(self, invalid_payload):
        with pytest.raises(ValidationError):
            GenerateOrdersRequest.model_validate(invalid_payload)

    def test_valid_concurrency_and_stagger_options(self):
        stat_req = GenerateOrdersRequest.model_validate(
            {
                "count": 4,
                "mode": "statistical",
                "max_concurrent_orders": 2,
                "stagger_gap_s": 15.0,
            }
        )
        assert stat_req.max_concurrent_orders == 2
        assert stat_req.stagger_gap_s == pytest.approx(15.0)

        exact_req = GenerateOrdersRequest.model_validate(
            {
                "mode": "exact",
                "max_concurrent_orders": 1,
                "stagger_gap_s": 0.0,
                "exact_orders": [
                    {"lines": [{"item_number": "SKU-1001", "cases_needed": 2}]}
                ],
            }
        )
        assert exact_req.max_concurrent_orders == 1
        assert exact_req.stagger_gap_s == 0.0

        zero_gap_without_max = GenerateOrdersRequest.model_validate(
            {"count": 2, "stagger_gap_s": 0.0}
        )
        assert zero_gap_without_max.max_concurrent_orders is None
        assert zero_gap_without_max.stagger_gap_s == 0.0

    @pytest.mark.parametrize(
        "invalid_payload",
        [
            {"max_concurrent_orders": 0},
            {"max_concurrent_orders": -2},
            {"stagger_gap_s": -0.1},
            {"stagger_gap_s": float("nan")},
            {"stagger_gap_s": float("inf")},
            {"max_concurrent_orders": 2, "stagger_gap_s": float("nan")},
            {"max_concurrent_orders": 2, "stagger_gap_s": float("inf")},
            {"stagger_gap_s": 10.0},
        ],
    )
    def test_invalid_concurrency_and_stagger_rejected(self, invalid_payload):
        with pytest.raises(ValidationError):
            GenerateOrdersRequest.model_validate(invalid_payload)


class TestPhase2BranchingAndCheckpointSchemas:
    def test_load_profile_request_checkpoint_create_new_and_conflicts(self):
        cid = uuid4()
        sid = uuid4()

        req_ckpt = LoadProfileRequest(
            profile_name="default_warehouse",
            checkpoint_id=cid,
            new_state_name="branch_from_ckpt",
        )
        assert req_ckpt.checkpoint_id == cid
        assert req_ckpt.state_id is None
        assert req_ckpt.create_new is False
        assert req_ckpt.master_seed is None

        req_new = LoadProfileRequest(
            profile_name="default_warehouse",
            create_new=True,
            new_state_name="genesis_run",
            master_seed=99,
        )
        assert req_new.create_new is True
        assert req_new.master_seed == 99

        with pytest.raises(ValidationError):
            LoadProfileRequest(
                profile_name="default_warehouse",
                state_id=sid,
                checkpoint_id=cid,
            )

        with pytest.raises(ValidationError):
            LoadProfileRequest(
                profile_name="default_warehouse",
                create_new=True,
                state_id=sid,
            )

        with pytest.raises(ValidationError):
            LoadProfileRequest(
                profile_name="default_warehouse",
                create_new=True,
                checkpoint_id=cid,
            )

    def test_simulation_control_branch_action_and_fields(self):
        cid = uuid4()
        req = SimulationControlRequest(
            action="branch",
            checkpoint_id=cid,
            new_state_name="branched_run",
            checkpoint_name="ckpt_1",
            target_sim_time=45.0,
        )
        assert req.action == "branch"
        assert req.checkpoint_id == cid
        assert req.new_state_name == "branched_run"
        assert req.checkpoint_name == "ckpt_1"
        assert req.target_sim_time == 45.0

    def test_saved_state_and_profile_lineage_defaults_and_round_trip(self):
        sid = uuid4()
        pid = uuid4()
        parent_sid = uuid4()
        parent_cid = uuid4()
        genesis_cid = uuid4()
        ckpt_id = uuid4()
        snap_id = uuid4()
        now = datetime.now(timezone.utc)

        legacy_item = SavedStateItem(
            state_id=sid,
            state_name="legacy_state",
            sim_time=0.0,
            status=SimulationRunStatus.INITIALIZED,
            created_at=now,
            updated_at=now,
        )
        assert legacy_item.parent_state_id is None
        assert legacy_item.parent_checkpoint_id is None
        assert legacy_item.genesis_checkpoint_id is None
        assert legacy_item.speed_multiplier == 1.0
        assert legacy_item.master_seed is None

        legacy_profile = ProfileWithStatesDTO(profile_name="default_warehouse")
        assert legacy_profile.profile_id is None
        assert legacy_profile.active_state_id is None

        populated_item = SavedStateItem(
            state_id=sid,
            state_name="branched_state",
            sim_time=120.0,
            status=SimulationRunStatus.PAUSED,
            created_at=now,
            updated_at=now,
            parent_state_id=parent_sid,
            parent_checkpoint_id=parent_cid,
            genesis_checkpoint_id=genesis_cid,
            speed_multiplier=5.0,
            master_seed=123,
            checkpoints=[
                CheckpointSummaryDTO(
                    checkpoint_id=ckpt_id,
                    active_state_id=sid,
                    snapshot_state_id=snap_id,
                    checkpoint_name="MANUAL-120",
                    checkpoint_type="MANUAL",
                    sim_time=120.0,
                    event_seq_at_snapshot=42,
                    state_digest="digest_120",
                    created_at=now,
                    parent_checkpoint_id=parent_cid,
                )
            ],
        )
        populated_profile = ProfileWithStatesDTO(
            profile_id=pid,
            profile_name="default_warehouse",
            active_state_id=sid,
            config_yaml="profile: {name: default_warehouse}",
            saved_states=[populated_item],
        )

        round_tripped = ProfileWithStatesDTO.model_validate_json(
            populated_profile.model_dump_json()
        )
        assert round_tripped.profile_id == pid
        assert round_tripped.active_state_id == sid
        assert round_tripped.saved_states[0].parent_state_id == parent_sid
        assert round_tripped.saved_states[0].parent_checkpoint_id == parent_cid
        assert round_tripped.saved_states[0].genesis_checkpoint_id == genesis_cid
        assert round_tripped.saved_states[0].speed_multiplier == 5.0
        assert round_tripped.saved_states[0].master_seed == 123
        assert round_tripped.saved_states[0].checkpoints[0].parent_checkpoint_id == parent_cid

    def test_checkpoint_and_branch_request_response_schemas(self):
        now = datetime.now(timezone.utc)
        snapshot = _make_dummy_snapshot()
        ckpt = CheckpointSummaryDTO(
            checkpoint_id=uuid4(),
            active_state_id=snapshot.state_id,
            snapshot_state_id=uuid4(),
            checkpoint_name="MANUAL-60",
            checkpoint_type="MANUAL",
            sim_time=60.0,
            event_seq_at_snapshot=10,
            state_digest="digest_60",
            created_at=now,
            parent_checkpoint_id=uuid4(),
        )

        create_req = CreateCheckpointRequest(
            checkpoint_name="MANUAL-60",
            target_sim_time=60.0,
            state_id=snapshot.state_id,
        )
        assert create_req.target_sim_time == 60.0

        with pytest.raises(ValidationError):
            CreateCheckpointRequest(target_sim_time=-0.01)

        ckpt_resp = CheckpointResponse(checkpoint=ckpt, snapshot=snapshot)
        ckpt_rt = CheckpointResponse.model_validate_json(ckpt_resp.model_dump_json())
        assert ckpt_rt.checkpoint.checkpoint_id == ckpt.checkpoint_id
        assert ckpt_rt.snapshot.state_id == snapshot.state_id

        branch_ckpt_req = BranchCheckpointRequest(new_state_name="branch_a", activate=False)
        assert branch_ckpt_req.new_state_name == "branch_a"
        assert branch_ckpt_req.activate is False
        assert BranchCheckpointRequest().activate is True

        branch_time_req = BranchAtTimeRequest(
            target_sim_time=0.0,
            new_state_name="branch_t0",
            checkpoint_name="ckpt_t0",
            state_id=snapshot.state_id,
            activate=True,
        )
        assert branch_time_req.target_sim_time == 0.0

        with pytest.raises(ValidationError):
            BranchAtTimeRequest(target_sim_time=-1.0)

        state_dto = StateSummaryDTO(
            state_id=uuid4(),
            profile_name="default_warehouse",
            state_name="branch_a",
            sim_time=60.0,
            speed_multiplier=1.0,
            status=SimulationRunStatus.PAUSED,
            hours_of_supply=4.5,
            master_seed=42,
            state_digest="digest_60",
            created_at=now,
            updated_at=now,
            parent_state_id=snapshot.state_id,
            parent_checkpoint_id=ckpt.checkpoint_id,
            genesis_checkpoint_id=uuid4(),
        )
        branch_resp = BranchStateResponse(
            state=state_dto,
            source_checkpoint_id=ckpt.checkpoint_id,
            snapshot=snapshot,
        )
        branch_rt = BranchStateResponse.model_validate_json(branch_resp.model_dump_json())
        assert branch_rt.source_checkpoint_id == ckpt.checkpoint_id
        assert branch_rt.state.parent_checkpoint_id == ckpt.checkpoint_id
        assert branch_rt.snapshot.state_id == snapshot.state_id

    def test_simulation_statistics_response_schema(self):
        sid = uuid4()
        stats = ExtendedSimulationStatistics(
            high_bay_pallets_total=12,
            high_bay_pallets_by_item={"SKU-1001": 7, "SKU-2001": 5},
            scp_reserve_cases_total=90,
            scp_reserve_cases_by_item={"SKU-1001": 40, "SKU-2001": 50},
            active_repacking_stations=2,
            active_tpos=4,
            active_picking_stations=3,
        )
        point = TimelinePoint(
            sim_time=30.0,
            scp_reserve_trays=10,
            scp_reserve_utilization_pct=5.0,
            hours_of_supply=4.0,
            high_bay_pallets_total=12,
            high_bay_pallets_by_item={"SKU-1001": 7, "SKU-2001": 5},
            scp_reserve_cases_total=90,
            scp_reserve_cases_by_item={"SKU-1001": 40, "SKU-2001": 50},
            active_repacking_stations=2,
            active_tpos=4,
            active_picking_stations=3,
        )
        marker = TimelineEventMarker(
            sim_time=30.0,
            marker_type="CHECKPOINT",
            label="MANUAL-30",
        )
        resp = SimulationStatisticsResponse(
            profile_id="default_warehouse",
            state_id=sid,
            sim_time=30.0,
            mode="REPLAY",
            current=stats,
            min_sim_time=0.0,
            max_sim_time=30.0,
            series=[point],
            markers=[marker],
        )
        rt = SimulationStatisticsResponse.model_validate_json(resp.model_dump_json())
        assert rt.profile_id == "default_warehouse"
        assert rt.state_id == sid
        assert rt.mode == "REPLAY"
        assert rt.current.high_bay_pallets_total == 12
        assert rt.current.active_tpos == 4
        assert len(rt.series) == 1
        assert len(rt.markers) == 1
