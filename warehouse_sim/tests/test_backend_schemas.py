"""Unit tests for backend Pydantic schemas, validation rules, and JSON serialization."""

from datetime import datetime, timezone
from uuid import uuid4

import pytest
from pydantic import ValidationError

from warehouse_sim.backend.schemas import (
    CheckpointSummaryDTO,
    CorridorTelemetry,
    EntityInspectorDetail,
    GenerateOrdersRequest,
    GenerateOrdersResponse,
    HighBayZoneState,
    InTransitLU,
    LoadProfileRequest,
    ProfileWithStatesDTO,
    QueuedLU,
    SavedStateItem,
    SCPReserveZoneState,
    ShippingBufferZoneState,
    SimulationControlRequest,
    SimulationRunStatus,
    SKUBreakdownItem,
    StationaryLUSummary,
    StationCardState,
    TimelineEventMarker,
    TimelinePoint,
    TimelineResponse,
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
from warehouse_sim.src.models import OrderStatus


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
