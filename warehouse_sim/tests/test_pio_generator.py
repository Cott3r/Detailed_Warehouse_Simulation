"""Unit tests for the PIO generator subsystem."""

import json
from uuid import UUID, uuid4, uuid5

import numpy as np
import pytest

from warehouse_sim.src.config_schema import (
    ExactOrderLineSpec,
    ExactOrderSpec,
    PIOGeneratorConfig,
    WarehouseConfig,
    load_warehouse_config,
)
from warehouse_sim.src.database import DatabaseManager, UnitOfWork
from warehouse_sim.src.generators.pio_generator import (
    ABCVelocityWeightedStrategy,
    BasePIOGenerationStrategy,
    ExactOrderStrategy,
    PIOGenerationContext,
    PIOStrategyRegistry,
    PickingOrderGenerator,
    StatisticalMultiSKUStrategy,
    sample_distribution,
    validate_concurrency_schedule_args,
)
from warehouse_sim.src.models import (
    CheckpointType,
    IncompatibleCubatureError,
    Item,
    LoadingAid,
    LoadingAidType,
    LoadingUnitCubature,
    OrderStatus,
    PackagingVersion,
    PickingOrder,
    PickingOrderLine,
    SimulationEventRecord,
    SimulationProfile,
    SimulationState,
    UnknownPIOStrategyError,
)


def _create_test_context(
    state_id: UUID | None = None,
    items: list[Item] | None = None,
    pkvs_by_item_id: dict[UUID, list[PackagingVersion]] | None = None,
    target_cubature: LoadingUnitCubature | None = None,
    config: PIOGeneratorConfig | None = None,
) -> PIOGenerationContext:
    """Helper to build a valid PIOGenerationContext."""
    st_id = state_id or uuid4()
    aid_id = uuid4()
    loading_aid = LoadingAid(
        id=aid_id,
        state_id=st_id,
        code="PAL-EURO",
        aid_type=LoadingAidType.PALLET,
        tare_weight_kg=25.0,
        own_volume_m3=0.144,
    )

    cubature = target_cubature or LoadingUnitCubature(
        id=uuid4(),
        state_id=st_id,
        loading_aid_id=aid_id,
        name="CUB-EURO-PALLET-STD",
        max_base_area_m2=0.96,
        max_height_m=1.8,
        max_total_volume_m3=1.728,
        max_load_volume_m3=1.584,
        max_weight_kg=800.0,
    )

    if items is None:
        item_list: list[Item] = []
        pkv_dict: dict[UUID, list[PackagingVersion]] = {}
        for i in range(1, 6):
            it_id = uuid4()
            it = Item(
                id=it_id,
                state_id=st_id,
                item_number=f"SKU-{i:03d}",
                name=f"Test Item {i}",
                weight_kg_per_case=10.0 + i * 2.0,
                abc_class="B",
            )
            pkv = PackagingVersion(
                id=uuid4(),
                state_id=st_id,
                item_id=it_id,
                version_code="PKV-01",
                layers_per_pallet=5,
                cases_per_layer=8,
                cases_per_pallet=40,
                case_length_m=0.3,
                case_width_m=0.2,
                case_height_m=0.15,
                case_volume_m3=round(0.3 * 0.2 * 0.15, 6),
            )
            it.default_pkv_id = pkv.id
            item_list.append(it)
            pkv_dict[it_id] = [pkv]
    else:
        item_list = items
        pkv_dict = pkvs_by_item_id or {}

    cfg = config or PIOGeneratorConfig(
        strategy_name="statistical_multi_sku",
        random_seed=42,
        avg_items_needed_per_order=3.0,
        sku_count_distribution="POISSON",
        avg_cases_per_item=4.0,
        cases_per_item_distribution="POISSON",
        simultaneous_items_picked=6,
    )

    return PIOGenerationContext(
        state_id=st_id,
        current_sim_time=0.0,
        config=cfg,
        available_items=item_list,
        pkvs_by_item_id=pkv_dict,
        target_cubature=cubature,
        target_loading_aid=loading_aid,
        fastest_picking_case_time_s=12.0,
        picking_reserve_to_station_transit_s=15.0,
    )


def test_strategy_registry_registration_and_lookup():
    """Verify registry lookups, case-insensitivity, unknown error, and plugin registration."""
    # Lookup built-in
    strat_cls = PIOStrategyRegistry.get("statistical_multi_sku")
    assert strat_cls is StatisticalMultiSKUStrategy

    # Case-insensitive
    assert PIOStrategyRegistry.get("STATISTICAL_MULTI_SKU") is StatisticalMultiSKUStrategy
    assert PIOStrategyRegistry.get("  Statistical_Multi_Sku  ") is StatisticalMultiSKUStrategy

    # Unknown strategy error
    with pytest.raises(UnknownPIOStrategyError) as exc_info:
        PIOStrategyRegistry.get("non_existent_strategy")
    assert "Unknown PIO generation strategy" in str(exc_info.value)
    assert "statistical_multi_sku" in str(exc_info.value)

    # Register custom plugin
    @PIOStrategyRegistry.register("custom_plugin_test")
    class CustomPluginStrategy(BasePIOGenerationStrategy):
        def generate_orders(
            self,
            context: PIOGenerationContext,
            batch_size: int | None = None,
            order_offset: int = 0,
        ) -> list[tuple[PickingOrder, list[PickingOrderLine]]]:
            return []

    assert PIOStrategyRegistry.get("custom_plugin_test") is CustomPluginStrategy
    inst = PIOStrategyRegistry.create(
        PIOGeneratorConfig(
            strategy_name="CUSTOM_PLUGIN_TEST",
            avg_items_needed_per_order=2.0,
        )
    )
    assert isinstance(inst, CustomPluginStrategy)


def test_statistical_distributions_sampling():
    """Test POISSON, NORMAL, UNIFORM, FIXED across 10,000 draws for mean and clipping."""
    rng = np.random.Generator(np.random.PCG64(42))
    n_draws = 10_000
    mu = 8.0

    # POISSON
    poisson_samples = [sample_distribution(rng, "POISSON", mu) for _ in range(n_draws)]
    assert all(x >= 1 for x in poisson_samples)
    assert abs(np.mean(poisson_samples) - mu) < 0.15

    # NORMAL
    normal_samples = [sample_distribution(rng, "NORMAL", mu) for _ in range(n_draws)]
    assert all(x >= 1 for x in normal_samples)
    assert abs(np.mean(normal_samples) - mu) < 0.15

    # UNIFORM (low=4, high=12) -> mean should be ~8.0
    uniform_samples = [sample_distribution(rng, "UNIFORM", mu) for _ in range(n_draws)]
    assert all(x >= 1 for x in uniform_samples)
    assert abs(np.mean(uniform_samples) - mu) < 0.15

    # FIXED
    fixed_samples = [sample_distribution(rng, "FIXED", mu) for _ in range(100)]
    assert all(x == 8 for x in fixed_samples)

    # Clipping with min_val and max_val
    clipped_samples = [
        sample_distribution(rng, "POISSON", mu=10.0, min_val=5, max_val=12)
        for _ in range(1000)
    ]
    assert all(5 <= x <= 12 for x in clipped_samples)

    # Invalid distribution raises ValueError
    with pytest.raises(ValueError) as exc:
        sample_distribution(rng, "WEIBULL", 5.0)
    assert "Unsupported distribution type" in str(exc.value)


def test_canonical_sku_sorting_invariance():
    """Verify that passing available_items in shuffled order yields identical results."""
    st_id = uuid4()
    items = []
    pkvs_by_id = {}
    names = ["SKU-E", "SKU-B", "SKU-A", "SKU-D", "SKU-C"]
    for i, name in enumerate(names, start=1):
        it_id = uuid4()
        it = Item(
            id=it_id,
            state_id=st_id,
            item_number=name,
            name=f"Item {name}",
            weight_kg_per_case=10.0 + i,
            abc_class="B",
        )
        pkv = PackagingVersion(
            id=uuid4(),
            state_id=st_id,
            item_id=it_id,
            version_code="PKV-01",
            layers_per_pallet=4,
            cases_per_layer=6,
            cases_per_pallet=24,
            case_length_m=0.3,
            case_width_m=0.2,
            case_height_m=0.1,
            case_volume_m3=round(0.3 * 0.2 * 0.1, 6),
        )
        it.default_pkv_id = pkv.id
        items.append(it)
        pkvs_by_id[it_id] = [pkv]

    # Context 1: items sorted by item_number
    items_sorted = sorted(items, key=lambda x: x.item_number)
    ctx1 = _create_test_context(
        state_id=st_id,
        items=items_sorted,
        pkvs_by_item_id=pkvs_by_id,
    )

    # Context 2: items shuffled differently
    items_shuffled = [items[4], items[0], items[2], items[1], items[3]]
    ctx2 = _create_test_context(
        state_id=st_id,
        items=items_shuffled,
        pkvs_by_item_id=pkvs_by_id,
    )

    strat1 = StatisticalMultiSKUStrategy(
        ctx1.config, np.random.Generator(np.random.PCG64(999))
    )
    strat2 = StatisticalMultiSKUStrategy(
        ctx2.config, np.random.Generator(np.random.PCG64(999))
    )

    orders1 = strat1.generate_orders(ctx1, batch_size=4)
    orders2 = strat2.generate_orders(ctx2, batch_size=4)

    assert len(orders1) == len(orders2) == 4
    for (ord1, lines1), (ord2, lines2) in zip(orders1, orders2, strict=True):
        assert ord1.pio_number == ord2.pio_number
        assert ord1.total_cases_required == ord2.total_cases_required
        assert ord1.planned_start_time == ord2.planned_start_time
        assert ord1.estimated_duration == ord2.estimated_duration
        assert len(lines1) == len(lines2)
        for l1, l2 in zip(lines1, lines2, strict=True):
            assert l1.item_id == l2.item_id
            assert l1.pkv_id == l2.pkv_id
            assert l1.cases_required == l2.cases_required
            assert l1.sequence_index == l2.sequence_index
            assert l1.line_sequence == l2.line_sequence


def test_pack_pattern_line_sequencing():
    """Verify lines are sorted by (-density, -layer_weight, -case_volume, item_number)."""
    st_id = uuid4()
    # Item A: Dense & heavy (density = 20 / 0.01 = 2000 kg/m3, layer_wt = 10 * 20 = 200 kg)
    # Item B: Medium density (density = 10 / 0.01 = 1000 kg/m3, layer_wt = 5 * 10 = 50 kg)
    # Item C: Low density (density = 5 / 0.02 = 250 kg/m3, layer_wt = 4 * 5 = 20 kg)
    # Item D: Same density as B (1000 kg/m3) but higher layer_wt (8 * 10 = 80 kg)
    items_data = [
        ("SKU-LOW", 5.0, 0.02, 4),      # density 250, layer_wt 20
        ("SKU-MED1", 10.0, 0.01, 5),    # density 1000, layer_wt 50
        ("SKU-MED2", 10.0, 0.01, 8),    # density 1000, layer_wt 80 -> should precede SKU-MED1
        ("SKU-HIGH", 20.0, 0.01, 10),   # density 2000, layer_wt 200 -> should be first
    ]

    items = []
    pkvs_by_id = {}
    for code, wt, vol, c_per_layer in items_data:
        it_id = uuid4()
        it = Item(
            id=it_id,
            state_id=st_id,
            item_number=code,
            name=f"Item {code}",
            weight_kg_per_case=wt,
        )
        pkv = PackagingVersion(
            id=uuid4(),
            state_id=st_id,
            item_id=it_id,
            version_code="PKV-01",
            layers_per_pallet=4,
            cases_per_layer=c_per_layer,
            cases_per_pallet=c_per_layer * 4,
            case_length_m=0.2,
            case_width_m=0.2,
            case_height_m=round(vol / 0.04, 6),
            case_volume_m3=vol,
        )
        it.default_pkv_id = pkv.id
        items.append(it)
        pkvs_by_id[it_id] = [pkv]

    # Force selecting all 4 items
    cfg = PIOGeneratorConfig(
        strategy_name="statistical_multi_sku",
        avg_items_needed_per_order=4.0,
        sku_count_distribution="FIXED",
        avg_cases_per_item=2.0,
        cases_per_item_distribution="FIXED",
    )
    ctx = _create_test_context(
        state_id=st_id,
        items=items,
        pkvs_by_item_id=pkvs_by_id,
        config=cfg,
    )

    strat = StatisticalMultiSKUStrategy(cfg, np.random.Generator(np.random.PCG64(123)))
    orders = strat.generate_orders(ctx, batch_size=1)
    assert len(orders) == 1
    _, lines = orders[0]
    assert len(lines) == 4

    # Check order of item_numbers
    id_to_item = {it.id: it for it in items}
    ordered_skus = [id_to_item[l.item_id].item_number for l in lines]
    assert ordered_skus == ["SKU-HIGH", "SKU-MED2", "SKU-MED1", "SKU-LOW"]

    # Check sequence indexing
    for i, line in enumerate(lines):
        assert line.sequence_index == i
        assert line.line_sequence == i + 1


def test_incompatible_cubature_error_raised():
    """Verify IncompatibleCubatureError when single case volume or weight exceeds cubature limit."""
    st_id = uuid4()
    # 1. Volume overflow
    item1 = Item(
        id=uuid4(),
        state_id=st_id,
        item_number="SKU-HUGE-VOL",
        name="Huge Volume Item",
        weight_kg_per_case=10.0,
    )
    pkv_huge_vol = PackagingVersion(
        id=uuid4(),
        state_id=st_id,
        item_id=item1.id,
        version_code="PKV-01",
        layers_per_pallet=1,
        cases_per_layer=1,
        cases_per_pallet=1,
        case_length_m=2.0,
        case_width_m=2.0,
        case_height_m=2.0,
        case_volume_m3=8.0,  # exceeds target cubature 1.584 m3
    )
    ctx_vol = _create_test_context(
        state_id=st_id,
        items=[item1],
        pkvs_by_item_id={item1.id: [pkv_huge_vol]},
    )
    strat = StatisticalMultiSKUStrategy(
        ctx_vol.config, np.random.Generator(np.random.PCG64(1))
    )
    with pytest.raises(IncompatibleCubatureError) as exc_vol:
        strat.generate_orders(ctx_vol, batch_size=1)
    assert "case volume" in str(exc_vol.value)
    assert "exceeds target cubature" in str(exc_vol.value)

    # 2. Weight overflow
    item2 = Item(
        id=uuid4(),
        state_id=st_id,
        item_number="SKU-HUGE-WT",
        name="Huge Weight Item",
        weight_kg_per_case=1200.0,  # exceeds max_weight_kg 800.0
    )
    pkv_normal = PackagingVersion(
        id=uuid4(),
        state_id=st_id,
        item_id=item2.id,
        version_code="PKV-01",
        layers_per_pallet=1,
        cases_per_layer=1,
        cases_per_pallet=1,
        case_length_m=0.3,
        case_width_m=0.2,
        case_height_m=0.1,
        case_volume_m3=0.006,
    )
    ctx_wt = _create_test_context(
        state_id=st_id,
        items=[item2],
        pkvs_by_item_id={item2.id: [pkv_normal]},
    )
    with pytest.raises(IncompatibleCubatureError) as exc_wt:
        strat.generate_orders(ctx_wt, batch_size=1)
    assert "case weight" in str(exc_wt.value)
    assert "exceeds target cubature" in str(exc_wt.value)


def test_prng_state_export_and_restore_pure_strategy():
    """Verify PCG64 PRNG state export and restore determinism."""
    ctx = _create_test_context()
    strat = StatisticalMultiSKUStrategy(
        ctx.config, np.random.Generator(np.random.PCG64(42))
    )

    # Generate first 5 orders
    orders_part1 = strat.generate_orders(ctx, batch_size=5)
    assert len(orders_part1) == 5

    # Export PRNG state
    saved_state = strat.export_rng_state()
    assert isinstance(saved_state, str)
    assert "state" in json.loads(saved_state)

    # Generate 5 more orders (call 2)
    orders_part2_original = strat.generate_orders(ctx, batch_size=5)
    assert len(orders_part2_original) == 5

    # Restore PRNG state
    strat.restore_rng_state(saved_state)

    # Generate 5 orders again (call 3)
    orders_part2_restored = strat.generate_orders(ctx, batch_size=5)
    assert len(orders_part2_restored) == 5

    # Orders from call 3 must be 100% identical to call 2
    for (ord_orig, lines_orig), (ord_rest, lines_rest) in zip(
        orders_part2_original, orders_part2_restored, strict=True
    ):
        assert ord_orig.pio_number == ord_rest.pio_number
        assert ord_orig.total_cases_required == ord_rest.total_cases_required
        assert ord_orig.planned_start_time == ord_rest.planned_start_time
        assert ord_orig.estimated_duration == ord_rest.estimated_duration
        assert ord_orig.planned_finish_time == ord_rest.planned_finish_time
        assert ord_orig.latest_finish_time == ord_rest.latest_finish_time
        assert len(lines_orig) == len(lines_rest)
        for lo, lr in zip(lines_orig, lines_rest, strict=True):
            assert lo.item_id == lr.item_id
            assert lo.pkv_id == lr.pkv_id
            assert lo.cases_required == lr.cases_required
            assert lo.sequence_index == lr.sequence_index
            assert lo.line_sequence == lr.line_sequence


def _populate_state_from_config(
    uow: UnitOfWork,
    config: WarehouseConfig,
    state_name: str = "test_state",
    master_seed: int = 42,
) -> SimulationState:
    profile = SimulationProfile(
        profile_name=config.profile_name,
        config_yaml="",
        config_hash="test_hash",
    )
    uow.profiles.save(profile)

    state = SimulationState(
        profile_id=profile.id,
        state_name=state_name,
        master_seed=master_seed,
    )
    uow.states.save(state)

    aid_map = {}
    for aid_cfg in config.loading_aids:
        aid = LoadingAid(
            state_id=state.id,
            code=aid_cfg.code,
            aid_type=LoadingAidType(aid_cfg.aid_type),
            tare_weight_kg=aid_cfg.tare_weight_kg,
            own_volume_m3=aid_cfg.own_volume_m3,
        )
        uow.inventory.save_loading_aid(aid)
        aid_map[aid_cfg.code] = aid.id

    for cub_cfg in config.cubatures:
        cub = LoadingUnitCubature(
            state_id=state.id,
            loading_aid_id=aid_map[cub_cfg.loading_aid_code],
            name=cub_cfg.name,
            max_base_area_m2=cub_cfg.max_base_area_m2,
            max_height_m=cub_cfg.max_height_m,
            max_total_volume_m3=cub_cfg.max_total_volume_m3,
            max_load_volume_m3=cub_cfg.max_load_volume_m3,
            max_weight_kg=cub_cfg.max_weight_kg,
        )
        uow.inventory.save_cubature(cub)

    for item_cfg in config.items:
        it = Item(
            state_id=state.id,
            item_number=item_cfg.item_number,
            name=item_cfg.name,
            weight_kg_per_case=item_cfg.weight_kg_per_case,
            abc_class=item_cfg.abc_class,
        )
        uow.inventory.save_item(it)

        default_pkv_id = None
        for pkv_cfg in item_cfg.packaging_versions:
            pkv = PackagingVersion(
                state_id=state.id,
                item_id=it.id,
                version_code=pkv_cfg.version_code,
                layers_per_pallet=pkv_cfg.layers_per_pallet,
                cases_per_layer=pkv_cfg.cases_per_layer,
                cases_per_pallet=pkv_cfg.layers_per_pallet * pkv_cfg.cases_per_layer,
                case_length_m=pkv_cfg.case_length_m,
                case_width_m=pkv_cfg.case_width_m,
                case_height_m=pkv_cfg.case_height_m,
                case_volume_m3=pkv_cfg.case_volume_m3,
                robot_depalletizable=pkv_cfg.robot_depalletizable if pkv_cfg.robot_depalletizable is not None else False,
                robot_palletizable=pkv_cfg.robot_palletizable,
            )
            uow.inventory.save_packaging_version(pkv)
            if pkv_cfg.version_code == item_cfg.default_pkv_code:
                default_pkv_id = pkv.id

        if default_pkv_id is not None:
            it.default_pkv_id = default_pkv_id
            uow.inventory.save_item(it)

    uow.session.flush()
    return state


def test_abc_velocity_weighting_distribution():
    """Verify ABCVelocityWeightedStrategy biases selection towards A items (70% vs 10%)."""
    st_id = uuid4()
    items = []
    pkvs_by_id = {}
    for cat in ["A", "B", "C"]:
        for idx in range(1, 3):
            item_num = f"SKU-{cat}{idx}"
            it_id = uuid4()
            it = Item(
                id=it_id,
                state_id=st_id,
                item_number=item_num,
                name=f"Item {item_num}",
                weight_kg_per_case=10.0,
                abc_class=cat,
            )
            pkv = PackagingVersion(
                id=uuid4(),
                state_id=st_id,
                item_id=it_id,
                version_code="PKV-01",
                layers_per_pallet=4,
                cases_per_layer=5,
                cases_per_pallet=20,
                case_length_m=0.3,
                case_width_m=0.2,
                case_height_m=0.1,
                case_volume_m3=0.006,
            )
            it.default_pkv_id = pkv.id
            items.append(it)
            pkvs_by_id[it_id] = [pkv]

    cfg = PIOGeneratorConfig(
        strategy_name="abc_velocity_weighted",
        random_seed=42,
        avg_items_needed_per_order=1.0,
        sku_count_distribution="FIXED",
        avg_cases_per_item=1.0,
        cases_per_item_distribution="FIXED",
        custom_options={"abc_weights": {"A": 0.70, "B": 0.20, "C": 0.10}},
    )
    ctx = _create_test_context(
        state_id=st_id,
        items=items,
        pkvs_by_item_id=pkvs_by_id,
        config=cfg,
    )

    strat = PIOStrategyRegistry.create(cfg)
    orders = strat.generate_orders(ctx, batch_size=1000)
    assert len(orders) == 1000

    item_lookup = {it.id: it for it in items}
    a_count = 0
    b_count = 0
    c_count = 0
    for _, lines in orders:
        assert len(lines) == 1
        it = item_lookup[lines[0].item_id]
        if it.abc_class == "A":
            a_count += 1
        elif it.abc_class == "B":
            b_count += 1
        elif it.abc_class == "C":
            c_count += 1

    prop_a = a_count / 1000.0
    prop_b = b_count / 1000.0
    prop_c = c_count / 1000.0

    assert 0.65 <= prop_a <= 0.75, f"Expected A ~0.70, got {prop_a}"
    assert 0.15 <= prop_b <= 0.25, f"Expected B ~0.20, got {prop_b}"
    assert 0.05 <= prop_c <= 0.15, f"Expected C ~0.10, got {prop_c}"
    assert a_count > 5 * c_count


def test_cubature_overflow_capping():
    """Verify that cubature_overflow_mode='cap' caps cases to fit max load volume and weight."""
    st_id = uuid4()
    aid_id = uuid4()
    loading_aid = LoadingAid(
        id=aid_id,
        state_id=st_id,
        code="PAL-SMALL",
        aid_type=LoadingAidType.PALLET,
        tare_weight_kg=10.0,
        own_volume_m3=0.01,
    )
    cubature = LoadingUnitCubature(
        id=uuid4(),
        state_id=st_id,
        loading_aid_id=aid_id,
        name="CUB-SMALL",
        max_base_area_m2=0.5,
        max_height_m=0.5,
        max_total_volume_m3=0.06,
        max_load_volume_m3=0.05,
        max_weight_kg=50.0,
    )

    it_id = uuid4()
    it = Item(
        id=it_id,
        state_id=st_id,
        item_number="SKU-HEAVY",
        name="Heavy Item",
        weight_kg_per_case=10.0,
    )
    pkv = PackagingVersion(
        id=uuid4(),
        state_id=st_id,
        item_id=it_id,
        version_code="PKV-01",
        layers_per_pallet=1,
        cases_per_layer=1,
        cases_per_pallet=1,
        case_length_m=0.2,
        case_width_m=0.2,
        case_height_m=0.25,
        case_volume_m3=0.01,
    )
    it.default_pkv_id = pkv.id

    # Request 10 cases (0.10 m3 > 0.05 m3, and 100 kg > 50 kg)
    cfg = PIOGeneratorConfig(
        strategy_name="statistical_multi_sku",
        random_seed=42,
        avg_items_needed_per_order=1.0,
        sku_count_distribution="FIXED",
        avg_cases_per_item=10.0,
        cases_per_item_distribution="FIXED",
        custom_options={"cubature_overflow_mode": "cap"},
    )
    ctx = _create_test_context(
        state_id=st_id,
        items=[it],
        pkvs_by_item_id={it_id: [pkv]},
        target_cubature=cubature,
        config=cfg,
    )

    strat = PIOStrategyRegistry.create(cfg)
    orders = strat.generate_orders(ctx, batch_size=1)
    assert len(orders) == 1
    ord1, lines1 = orders[0]
    assert ord1.total_cases_required == 5
    assert lines1[0].cases_required == 5
    assert ord1.total_cases_required * pkv.case_volume_m3 <= cubature.max_load_volume_m3 + 1e-6
    assert ord1.total_cases_required * it.weight_kg_per_case <= cubature.max_weight_kg + 1e-6


def test_cubature_overflow_splitting():
    """Verify that cubature_overflow_mode='split' partitions excess cases into companion orders."""
    st_id = uuid4()
    aid_id = uuid4()
    loading_aid = LoadingAid(
        id=aid_id,
        state_id=st_id,
        code="PAL-SMALL",
        aid_type=LoadingAidType.PALLET,
        tare_weight_kg=10.0,
        own_volume_m3=0.01,
    )
    cubature = LoadingUnitCubature(
        id=uuid4(),
        state_id=st_id,
        loading_aid_id=aid_id,
        name="CUB-SMALL",
        max_base_area_m2=0.5,
        max_height_m=0.5,
        max_total_volume_m3=0.06,
        max_load_volume_m3=0.05,
        max_weight_kg=200.0,
    )

    it_id = uuid4()
    it = Item(
        id=it_id,
        state_id=st_id,
        item_number="SKU-SPLIT",
        name="Splittable Item",
        weight_kg_per_case=5.0,
    )
    pkv = PackagingVersion(
        id=uuid4(),
        state_id=st_id,
        item_id=it_id,
        version_code="PKV-01",
        layers_per_pallet=1,
        cases_per_layer=1,
        cases_per_pallet=1,
        case_length_m=0.2,
        case_width_m=0.2,
        case_height_m=0.25,
        case_volume_m3=0.01,
    )
    it.default_pkv_id = pkv.id

    # Request 12 cases in 1 order
    cfg = PIOGeneratorConfig(
        strategy_name="statistical_multi_sku",
        random_seed=42,
        avg_items_needed_per_order=1.0,
        sku_count_distribution="FIXED",
        avg_cases_per_item=12.0,
        cases_per_item_distribution="FIXED",
        custom_options={"cubature_overflow_mode": "split"},
    )
    ctx = _create_test_context(
        state_id=st_id,
        items=[it],
        pkvs_by_item_id={it_id: [pkv]},
        target_cubature=cubature,
        config=cfg,
    )

    strat = PIOStrategyRegistry.create(cfg)
    orders = strat.generate_orders(ctx, batch_size=1)
    assert len(orders) == 3
    cases_per_pallet = [o.total_cases_required for o, _ in orders]
    assert cases_per_pallet == [5, 5, 2]
    assert sum(cases_per_pallet) == 12

    for ord_i, lines_i in orders:
        assert ord_i.status == OrderStatus.PLANNED
        assert ord_i.total_cases_required * pkv.case_volume_m3 <= cubature.max_load_volume_m3 + 1e-6
        assert ord_i.total_cases_required * it.weight_kg_per_case <= cubature.max_weight_kg + 1e-6
        assert len(lines_i) == 1
        assert lines_i[0].sequence_index == 0
        assert lines_i[0].line_sequence == 1


def test_schedule_calculations():
    """Verify formula accuracy for planned_start, estimated_duration, planned_finish, latest_finish."""
    st_id = uuid4()
    it_id = uuid4()
    it = Item(
        id=it_id,
        state_id=st_id,
        item_number="SKU-TIME",
        name="Timed Item",
        weight_kg_per_case=5.0,
    )
    pkv = PackagingVersion(
        id=uuid4(),
        state_id=st_id,
        item_id=it_id,
        version_code="PKV-01",
        layers_per_pallet=1,
        cases_per_layer=1,
        cases_per_pallet=1,
        case_length_m=0.2,
        case_width_m=0.2,
        case_height_m=0.1,
        case_volume_m3=0.004,
    )
    it.default_pkv_id = pkv.id

    cfg = PIOGeneratorConfig(
        avg_items_needed_per_order=1.0,
        sku_count_distribution="FIXED",
        avg_cases_per_item=7.0,
        cases_per_item_distribution="FIXED",
        planned_start_lead_time_s=500.0,
        staging_slack_time_s=1200.0,
    )
    ctx = _create_test_context(
        state_id=st_id,
        items=[it],
        pkvs_by_item_id={it_id: [pkv]},
        config=cfg,
    )

    strat = PIOStrategyRegistry.create(cfg)
    orders = strat.generate_orders(ctx, batch_size=1)
    assert len(orders) == 1
    ord1, _ = orders[0]

    assert ord1.total_cases_required == 7
    expected_start = round(0.0 + 500.0, 6)
    expected_duration = round(7 * 12.0 + 15.0, 6)  # 84.0 + 15.0 = 99.0
    expected_finish = round(expected_start + expected_duration, 6)  # 599.0
    expected_latest = round(expected_finish + 1200.0, 6)  # 1799.0

    assert ord1.planned_start_time == expected_start
    assert ord1.estimated_duration == expected_duration
    assert ord1.planned_finish_time == expected_finish
    assert ord1.latest_finish_time == expected_latest
    assert ord1.status == OrderStatus.PLANNED


def test_database_generate_and_persist():
    """Verify coordinator generate_and_persist writes orders, lines, event records to SQLite."""
    config = load_warehouse_config("warehouse_sim/config/default_warehouse.yaml")
    db = DatabaseManager("sqlite:///:memory:")
    db.create_db_and_tables()

    with db.unit_of_work() as uow:
        state = _populate_state_from_config(uow, config)
        initial_rng_json = state.rng_state_json

        gen = PickingOrderGenerator(config.pio_generator)
        created_orders = gen.generate_and_persist(uow, state.id, config, batch_size=3)
        assert len(created_orders) >= 3

        db_orders = uow.orders.get_picking_orders(state.id)
        assert len(db_orders) == len(created_orders)

        assert db_orders[0].pio_number == "PIO-000001"
        for order in db_orders:
            assert order.status == OrderStatus.PLANNED
            assert order.pio_number.startswith("PIO-")
            assert len(order.pio_number) == 10  # "PIO-" + 6 digits
            lines = uow.orders.get_picking_order_lines(order.id)
            assert len(lines) > 0
            for idx, line in enumerate(lines):
                assert line.sequence_index == idx
                assert line.line_sequence == idx + 1
                assert line.pio_id == order.id

        assert state.rng_state_json != initial_rng_json
        assert len(state.rng_state_json) > 10

        events = uow.states.get_events(state.id)
        pio_events = [e for e in events if e.event_type == "PIO_BATCH_GENERATED"]
        assert len(pio_events) == 1
        payload = json.loads(pio_events[0].payload_json)
        assert payload["orders_generated"] == len(created_orders)


def test_cross_run_determinism_and_state_restore():
    """Verify bit-for-bit identity across repeated generation after checkpoint restore."""
    config = load_warehouse_config("warehouse_sim/config/default_warehouse.yaml")
    db = DatabaseManager("sqlite:///:memory:")
    db.create_db_and_tables()

    # 1. Initialize and generate 5 orders
    with db.unit_of_work() as uow:
        state = _populate_state_from_config(uow, config, master_seed=42)
        gen = PickingOrderGenerator(config.pio_generator)
        gen.generate_and_persist(uow, state.id, config, batch_size=5)
        ckpt = uow.states.create_checkpoint(state.id, "after_batch_1", CheckpointType.MANUAL)
        state_id = state.id
        ckpt_id = ckpt.id

    # 2. Generate 5 more orders (call 2)
    with db.unit_of_work() as uow:
        gen = PickingOrderGenerator(config.pio_generator)
        orig_batch = gen.generate_and_persist(uow, state_id, config, batch_size=5)
        orig_data = [
            (
                o.id,
                o.pio_number,
                o.total_cases_required,
                o.planned_start_time,
                o.estimated_duration,
                [
                    (l.id, l.item_id, l.pkv_id, l.cases_required, l.sequence_index)
                    for l in o.lines
                ],
            )
            for o in orig_batch
        ]

    # 3. Restore checkpoint
    with db.unit_of_work() as uow:
        uow.states.restore_checkpoint_into_active(state_id, ckpt_id)

    # 4. Generate 5 orders again (call 3)
    with db.unit_of_work() as uow:
        gen = PickingOrderGenerator(config.pio_generator)
        restored_batch = gen.generate_and_persist(uow, state_id, config, batch_size=5)
        restored_data = [
            (
                o.id,
                o.pio_number,
                o.total_cases_required,
                o.planned_start_time,
                o.estimated_duration,
                [
                    (l.id, l.item_id, l.pkv_id, l.cases_required, l.sequence_index)
                    for l in o.lines
                ],
            )
            for o in restored_batch
        ]

    # 5. Assert 100% bit-for-bit identical
    assert orig_data == restored_data


def test_exact_strategy_registry_lookup():
    """Verify ExactOrderStrategy registration under 'exact_orders' and 'exact'."""
    assert PIOStrategyRegistry.get("exact_orders") is ExactOrderStrategy
    assert PIOStrategyRegistry.get("exact") is ExactOrderStrategy
    assert PIOStrategyRegistry.get("EXACT_ORDERS") is ExactOrderStrategy
    assert PIOStrategyRegistry.get("  Exact  ") is ExactOrderStrategy

    cfg = PIOGeneratorConfig(
        strategy_name="exact_orders",
        avg_items_needed_per_order=2.0,
        exact_orders=[
            ExactOrderSpec(lines=[ExactOrderLineSpec(item_number="SKU-001", cases_needed=2)])
        ],
    )
    inst = PIOStrategyRegistry.create(cfg)
    assert isinstance(inst, ExactOrderStrategy)


@pytest.mark.parametrize("strategy_name", ["statistical_multi_sku", "abc_velocity_weighted"])
def test_auto_wave_batch_size_and_legacy_fallback(strategy_name: str):
    """Verify auto_wave_batch_size overrides implicit wave sizing while None preserves legacy formula."""
    cfg_legacy = PIOGeneratorConfig(
        strategy_name=strategy_name,
        random_seed=42,
        avg_items_needed_per_order=2.0,
        sku_count_distribution="FIXED",
        avg_cases_per_item=1.0,
        cases_per_item_distribution="FIXED",
        simultaneous_items_picked=6,  # legacy: round(6 / 2.0) == 3
        auto_wave_batch_size=None,
    )
    ctx_legacy = _create_test_context(config=cfg_legacy)
    strat_legacy = PIOStrategyRegistry.create(cfg_legacy)
    orders_legacy = strat_legacy.generate_orders(ctx_legacy, batch_size=None)
    assert len(orders_legacy) == 3

    cfg_override = cfg_legacy.model_copy(update={"auto_wave_batch_size": 4})
    ctx_override = _create_test_context(
        state_id=ctx_legacy.state_id,
        items=ctx_legacy.available_items,
        pkvs_by_item_id=ctx_legacy.pkvs_by_item_id,
        target_cubature=ctx_legacy.target_cubature,
        config=cfg_override,
    )
    strat_override = PIOStrategyRegistry.create(cfg_override)
    orders_override = strat_override.generate_orders(ctx_override, batch_size=None)
    assert len(orders_override) == 4

    # Explicit batch_size argument still takes precedence over auto_wave_batch_size
    orders_explicit = strat_override.generate_orders(ctx_override, batch_size=2)
    assert len(orders_explicit) == 2


def test_exact_order_strategy_specs_aggregation_sorting_and_timing():
    """Verify ExactOrderStrategy SKU/case matching, duplicate aggregation, pack-pattern order, timing, and zero PRNG touch."""
    st_id = uuid4()
    items_data = [
        ("SKU-LOW", 5.0, 0.02, 4),      # density 250
        ("SKU-MED", 10.0, 0.01, 6),     # density 1000
        ("SKU-HIGH", 20.0, 0.01, 10),   # density 2000
    ]
    items: list[Item] = []
    pkvs_by_id: dict[UUID, list[PackagingVersion]] = {}
    for code, wt, vol, c_per_layer in items_data:
        it_id = uuid4()
        it = Item(
            id=it_id,
            state_id=st_id,
            item_number=code,
            name=f"Item {code}",
            weight_kg_per_case=wt,
        )
        pkv = PackagingVersion(
            id=uuid4(),
            state_id=st_id,
            item_id=it_id,
            version_code="PKV-01",
            layers_per_pallet=4,
            cases_per_layer=c_per_layer,
            cases_per_pallet=c_per_layer * 4,
            case_length_m=0.2,
            case_width_m=0.2,
            case_height_m=round(vol / 0.04, 6),
            case_volume_m3=vol,
        )
        it.default_pkv_id = pkv.id
        items.append(it)
        pkvs_by_id[it_id] = [pkv]

    cfg = PIOGeneratorConfig(
        strategy_name="exact_orders",
        avg_items_needed_per_order=1.0,
        planned_start_lead_time_s=600.0,
        staging_slack_time_s=1800.0,
    )
    ctx = _create_test_context(
        state_id=st_id,
        items=items,
        pkvs_by_item_id=pkvs_by_id,
        config=cfg,
    )

    rng = np.random.Generator(np.random.PCG64(1234))
    rng_before = json.dumps(rng.bit_generator.state)
    strat = ExactOrderStrategy(cfg, rng)

    assert strat.generate_from_specs(ctx, []) == []

    specs = [
        ExactOrderSpec(
            lines=[
                ExactOrderLineSpec(item_number="SKU-LOW", cases_needed=2),
                ExactOrderLineSpec(item_number="SKU-HIGH", cases_needed=3),
                ExactOrderLineSpec(item_number="SKU-LOW", cases_needed=4),
                ExactOrderLineSpec(item_number="SKU-MED", cases_needed=5),
            ],
            planned_start_lead_time_s=0.0,
            staging_slack_time_s=900.0,
        ),
        ExactOrderSpec(
            lines=[ExactOrderLineSpec(item_number="SKU-MED", cases_needed=3)],
        ),
    ]

    generated = strat.generate_from_specs(ctx, specs)
    rng_after = json.dumps(rng.bit_generator.state)
    assert rng_before == rng_after

    assert len(generated) == 2
    item_by_id = {it.id: it for it in items}

    ord1, lines1 = generated[0]
    assert ord1.total_cases_required == 14  # 3 + 5 + (2 + 4)
    ordered_skus_1 = [item_by_id[l.item_id].item_number for l in lines1]
    assert ordered_skus_1 == ["SKU-HIGH", "SKU-MED", "SKU-LOW"]
    assert [l.cases_required for l in lines1] == [3, 5, 6]
    assert [l.sequence_index for l in lines1] == [0, 1, 2]

    # Explicit 0.0 lead time and 900.0 slack override applied
    expected_start_1 = round(ctx.current_sim_time + 0.0, 6)
    expected_dur_1 = round(14 * 12.0 + 15.0, 6)
    assert ord1.planned_start_time == expected_start_1
    assert ord1.estimated_duration == expected_dur_1
    assert ord1.planned_finish_time == round(expected_start_1 + expected_dur_1, 6)
    assert ord1.latest_finish_time == round(expected_start_1 + expected_dur_1 + 900.0, 6)

    # Order 2 falls back to config defaults
    ord2, lines2 = generated[1]
    assert len(lines2) == 1
    assert ord2.total_cases_required == 3
    expected_start_2 = round(ctx.current_sim_time + 600.0, 6)
    expected_dur_2 = round(3 * 12.0 + 15.0, 6)
    assert ord2.planned_start_time == expected_start_2
    assert ord2.latest_finish_time == round(expected_start_2 + expected_dur_2 + 1800.0, 6)

    # ExactOrderStrategy.generate_orders respects batch_size slicing
    cfg_with_specs = cfg.model_copy(update={"exact_orders": specs})
    strat_slice = ExactOrderStrategy(cfg_with_specs, rng)
    assert len(strat_slice.generate_orders(ctx, batch_size=1)) == 1
    assert len(strat_slice.generate_orders(ctx, batch_size=None)) == 2


def test_exact_order_strategy_cubature_split_cap_and_validation_errors():
    """Verify split/cap cubature partitioning, unknown SKU ValueError, and single-case IncompatibleCubatureError."""
    st_id = uuid4()
    aid_id = uuid4()
    cubature = LoadingUnitCubature(
        id=uuid4(),
        state_id=st_id,
        loading_aid_id=aid_id,
        name="CUB-SMALL",
        max_base_area_m2=0.5,
        max_height_m=0.5,
        max_total_volume_m3=0.06,
        max_load_volume_m3=0.05,
        max_weight_kg=100.0,
    )

    it_ok = Item(
        id=uuid4(),
        state_id=st_id,
        item_number="SKU-FIT",
        name="Fit Item",
        weight_kg_per_case=5.0,
    )
    pkv_ok = PackagingVersion(
        id=uuid4(),
        state_id=st_id,
        item_id=it_ok.id,
        version_code="PKV-01",
        layers_per_pallet=1,
        cases_per_layer=1,
        cases_per_pallet=1,
        case_length_m=0.2,
        case_width_m=0.2,
        case_height_m=0.25,
        case_volume_m3=0.01,
    )
    it_ok.default_pkv_id = pkv_ok.id

    it_heavy = Item(
        id=uuid4(),
        state_id=st_id,
        item_number="SKU-OVERWEIGHT",
        name="Heavy Item",
        weight_kg_per_case=120.0,  # > 100 kg
    )
    pkv_heavy = PackagingVersion(
        id=uuid4(),
        state_id=st_id,
        item_id=it_heavy.id,
        version_code="PKV-01",
        layers_per_pallet=1,
        cases_per_layer=1,
        cases_per_pallet=1,
        case_length_m=0.2,
        case_width_m=0.2,
        case_height_m=0.25,
        case_volume_m3=0.01,
    )
    it_heavy.default_pkv_id = pkv_heavy.id

    it_huge_vol = Item(
        id=uuid4(),
        state_id=st_id,
        item_number="SKU-OVERVOL",
        name="Huge Vol Item",
        weight_kg_per_case=5.0,
    )
    pkv_huge_vol = PackagingVersion(
        id=uuid4(),
        state_id=st_id,
        item_id=it_huge_vol.id,
        version_code="PKV-01",
        layers_per_pallet=1,
        cases_per_layer=1,
        cases_per_pallet=1,
        case_length_m=0.5,
        case_width_m=0.5,
        case_height_m=0.4,
        case_volume_m3=0.10,  # > 0.05 m3
    )
    it_huge_vol.default_pkv_id = pkv_huge_vol.id

    items = [it_ok, it_heavy, it_huge_vol]
    pkvs = {it_ok.id: [pkv_ok], it_heavy.id: [pkv_heavy], it_huge_vol.id: [pkv_huge_vol]}
    spec_12 = [ExactOrderSpec(lines=[ExactOrderLineSpec(item_number="SKU-FIT", cases_needed=12)])]

    # Split mode: 12 cases * 0.01 m3 vs 0.05 m3 max -> [5, 5, 2]
    cfg_split = PIOGeneratorConfig(
        strategy_name="exact_orders",
        avg_items_needed_per_order=1.0,
        custom_options={"cubature_overflow_mode": "split"},
    )
    ctx_split = _create_test_context(
        state_id=st_id, items=items, pkvs_by_item_id=pkvs, target_cubature=cubature, config=cfg_split
    )
    split_orders = ExactOrderStrategy(cfg_split, np.random.Generator(np.random.PCG64(1))).generate_from_specs(
        ctx_split, spec_12
    )
    assert [o.total_cases_required for o, _ in split_orders] == [5, 5, 2]

    # Cap mode: caps to 5 cases on single pallet
    cfg_cap = cfg_split.model_copy(update={"custom_options": {"cubature_overflow_mode": "cap"}})
    ctx_cap = _create_test_context(
        state_id=st_id, items=items, pkvs_by_item_id=pkvs, target_cubature=cubature, config=cfg_cap
    )
    cap_orders = ExactOrderStrategy(cfg_cap, np.random.Generator(np.random.PCG64(1))).generate_from_specs(
        ctx_cap, spec_12
    )
    assert [o.total_cases_required for o, _ in cap_orders] == [5]

    # Unknown SKU raises ValueError
    strat = ExactOrderStrategy(cfg_split, np.random.Generator(np.random.PCG64(1)))
    with pytest.raises(ValueError, match="Unknown SKU item_number 'SKU-MISSING'"):
        strat.generate_from_specs(
            ctx_split,
            [ExactOrderSpec(lines=[ExactOrderLineSpec(item_number="SKU-MISSING", cases_needed=1)])],
        )

    # Oversized single case weight or volume raises IncompatibleCubatureError
    with pytest.raises(IncompatibleCubatureError, match="case weight"):
        strat.generate_from_specs(
            ctx_split,
            [ExactOrderSpec(lines=[ExactOrderLineSpec(item_number="SKU-OVERWEIGHT", cases_needed=1)])],
        )

    with pytest.raises(IncompatibleCubatureError, match="case volume"):
        strat.generate_from_specs(
            ctx_split,
            [ExactOrderSpec(lines=[ExactOrderLineSpec(item_number="SKU-OVERVOL", cases_needed=1)])],
        )


def test_generate_exact_orders_persistence_and_prng_invariance():
    """Verify generate_exact_orders() persists uuid5 IDs, PIO-000001 numbering, events, and zero PRNG drift."""
    config = load_warehouse_config("warehouse_sim/config/default_warehouse.yaml")
    db = DatabaseManager("sqlite:///:memory:")
    db.create_db_and_tables()

    exact_specs = [
        ExactOrderSpec(
            lines=[
                ExactOrderLineSpec(item_number="SKU-1001", cases_needed=3),
                ExactOrderLineSpec(item_number="SKU-2001", cases_needed=2),
            ]
        )
    ]

    with db.unit_of_work() as uow:
        cfg_control = config.model_copy(update={"profile_name": "profile_control"})
        cfg_exact = config.model_copy(update={"profile_name": "profile_exact_then_stat"})
        state_control = _populate_state_from_config(uow, cfg_control, state_name="control", master_seed=42)
        state_exact = _populate_state_from_config(uow, cfg_exact, state_name="exact_then_stat", master_seed=42)

        gen_control = PickingOrderGenerator(cfg_control.pio_generator)
        gen_exact = PickingOrderGenerator(cfg_exact.pio_generator)

        # Empty specs guard
        with pytest.raises(ValueError, match="at least one ExactOrderSpec"):
            gen_exact.generate_exact_orders(uow, state_exact.id, cfg_exact, [])

        # Before exact generation: rng_state_json must remain untouched bit-for-bit
        rng_before_initial = state_exact.rng_state_json
        persisted_exact = gen_exact.generate_exact_orders(uow, state_exact.id, cfg_exact, exact_specs)
        assert state_exact.rng_state_json == rng_before_initial

        assert len(persisted_exact) == 1
        pio = persisted_exact[0]
        assert pio.pio_number == "PIO-000001"
        assert pio.id == uuid5(state_exact.id, "PIO:1")
        assert pio.total_cases_required == 5
        assert [l.id for l in pio.lines] == [
            uuid5(state_exact.id, "POL:2"),
            uuid5(state_exact.id, "POL:3"),
        ]

        events = uow.states.get_events(state_exact.id)
        pio_events = [e for e in events if e.event_type == "PIO_BATCH_GENERATED"]
        assert len(pio_events) == 1
        payload = json.loads(pio_events[0].payload_json)
        assert payload["orders_generated"] == 1
        assert payload["order_numbers"] == ["PIO-000001"]
        assert payload["mode"] == "exact"

        # Subsequent statistical wave matches control run identically (item_number, pkv version, cases_required, PRNG state)
        control_stat = gen_control.generate_and_persist(uow, state_control.id, cfg_control, batch_size=3)
        exact_then_stat = gen_exact.generate_and_persist(uow, state_exact.id, cfg_exact, batch_size=3)

        control_items = {it.id: it.item_number for it in uow.inventory.get_items(state_control.id)}
        exact_items = {it.id: it.item_number for it in uow.inventory.get_items(state_exact.id)}

        assert [
            [(control_items[l.item_id], l.cases_required) for l in o.lines]
            for o in control_stat
        ] == [
            [(exact_items[l.item_id], l.cases_required) for l in o.lines]
            for o in exact_then_stat
        ]
        assert state_control.rng_state_json == state_exact.rng_state_json

        # Also verify exact generation AFTER statistical generation keeps populated rng_state_json identical
        rng_populated = state_exact.rng_state_json
        assert rng_populated != "{}"
        gen_exact.generate_exact_orders(uow, state_exact.id, cfg_exact, exact_specs)
        assert state_exact.rng_state_json == rng_populated


def test_generate_wave_exact_repeat_and_exact_queue_modes():
    """Verify generate_wave() across exact_repeat, exact_queue(stop), and exact_queue(fallback_statistical)."""
    base_config = load_warehouse_config("warehouse_sim/config/default_warehouse.yaml")
    db = DatabaseManager("sqlite:///:memory:")
    db.create_db_and_tables()

    repeat_specs = [
        ExactOrderSpec(lines=[ExactOrderLineSpec(item_number="SKU-1001", cases_needed=4)]),
        ExactOrderSpec(lines=[ExactOrderLineSpec(item_number="SKU-1002", cases_needed=2)]),
    ]
    queue_waves = [
        [ExactOrderSpec(lines=[ExactOrderLineSpec(item_number="SKU-1001", cases_needed=3)])],
        [ExactOrderSpec(lines=[ExactOrderLineSpec(item_number="SKU-2001", cases_needed=5)])],
    ]

    with db.unit_of_work() as uow:
        # 1. exact_repeat mode
        cfg_repeat = base_config.model_copy(
            update={
                "profile_name": "profile_repeat",
                "pio_generator": base_config.pio_generator.model_copy(
                    update={"auto_mode": "exact_repeat", "exact_orders": repeat_specs}
                ),
            }
        )
        st_repeat = _populate_state_from_config(uow, cfg_repeat, state_name="repeat_state")
        gen_repeat = PickingOrderGenerator(cfg_repeat.pio_generator)
        rng_init_repeat = st_repeat.rng_state_json

        w1_orders, w1_cont = gen_repeat.generate_wave(uow, st_repeat.id, cfg_repeat)
        w2_orders, w2_cont = gen_repeat.generate_wave(uow, st_repeat.id, cfg_repeat)
        assert w1_cont is True
        assert w2_cont is True
        assert st_repeat.exact_wave_cursor == 0
        assert st_repeat.rng_state_json == rng_init_repeat
        assert [o.total_cases_required for o in w1_orders] == [4, 2]
        assert [o.total_cases_required for o in w2_orders] == [4, 2]
        # Each order consumes 1 PIO seq + 1 POL seq -> PIO-000001, PIO-000003, PIO-000005, PIO-000007
        assert [o.pio_number for o in w1_orders] == ["PIO-000001", "PIO-000003"]
        assert [o.pio_number for o in w2_orders] == ["PIO-000005", "PIO-000007"]

        repeat_events = [
            json.loads(e.payload_json)
            for e in uow.states.get_events(st_repeat.id)
            if e.event_type == "PIO_BATCH_GENERATED"
        ]
        assert [p["mode"] for p in repeat_events] == ["exact_repeat", "exact_repeat"]

        # 2. exact_queue + queue_exhausted_behavior="stop"
        cfg_queue_stop = base_config.model_copy(
            update={
                "profile_name": "profile_queue_stop",
                "pio_generator": base_config.pio_generator.model_copy(
                    update={
                        "auto_mode": "exact_queue",
                        "exact_wave_queue": queue_waves,
                        "queue_exhausted_behavior": "stop",
                    }
                ),
            }
        )
        st_stop = _populate_state_from_config(uow, cfg_queue_stop, state_name="queue_stop")
        gen_stop = PickingOrderGenerator(cfg_queue_stop.pio_generator)
        rng_init_stop = st_stop.rng_state_json

        q1_orders, q1_cont = gen_stop.generate_wave(uow, st_stop.id, cfg_queue_stop)
        assert st_stop.exact_wave_cursor == 1
        assert q1_cont is True
        assert [o.total_cases_required for o in q1_orders] == [3]

        q2_orders, q2_cont = gen_stop.generate_wave(uow, st_stop.id, cfg_queue_stop)
        assert st_stop.exact_wave_cursor == 2
        assert q2_cont is False
        assert [o.total_cases_required for o in q2_orders] == [5]
        assert st_stop.rng_state_json == rng_init_stop

        # Subsequent wave after exhaustion returns empty and False without advancing cursor
        q3_orders, q3_cont = gen_stop.generate_wave(uow, st_stop.id, cfg_queue_stop)
        assert q3_orders == []
        assert q3_cont is False
        assert st_stop.exact_wave_cursor == 2

        stop_events = [
            json.loads(e.payload_json)
            for e in uow.states.get_events(st_stop.id)
            if e.event_type == "PIO_BATCH_GENERATED"
        ]
        assert stop_events == [
            {"orders_generated": 1, "order_numbers": ["PIO-000001"], "mode": "exact_queue", "wave_index": 0},
            {"orders_generated": 1, "order_numbers": ["PIO-000003"], "mode": "exact_queue", "wave_index": 1},
        ]

        # 3. exact_queue + queue_exhausted_behavior="fallback_statistical"
        cfg_queue_fb = base_config.model_copy(
            update={
                "profile_name": "profile_queue_fb",
                "pio_generator": base_config.pio_generator.model_copy(
                    update={
                        "auto_mode": "exact_queue",
                        "exact_wave_queue": queue_waves,
                        "queue_exhausted_behavior": "fallback_statistical",
                        "auto_wave_batch_size": 2,
                    }
                ),
            }
        )
        st_fb = _populate_state_from_config(uow, cfg_queue_fb, state_name="queue_fb")
        gen_fb = PickingOrderGenerator(cfg_queue_fb.pio_generator)
        rng_init_fb = st_fb.rng_state_json

        fb_w1, fb_c1 = gen_fb.generate_wave(uow, st_fb.id, cfg_queue_fb)
        fb_w2, fb_c2 = gen_fb.generate_wave(uow, st_fb.id, cfg_queue_fb)
        assert fb_c1 is True and fb_c2 is True
        assert st_fb.exact_wave_cursor == 2
        assert [o.total_cases_required for o in fb_w1] == [3]
        assert [o.total_cases_required for o in fb_w2] == [5]
        assert st_fb.rng_state_json == rng_init_fb

        # Wave 3 falls back to statistical generation with auto_wave_batch_size=2
        fb_w3, fb_c3 = gen_fb.generate_wave(uow, st_fb.id, cfg_queue_fb)
        assert fb_c3 is True
        assert len(fb_w3) >= 2
        assert st_fb.rng_state_json != rng_init_fb
        assert st_fb.exact_wave_cursor == 2

        # 4. statistical auto_mode via generate_wave()
        cfg_stat = base_config.model_copy(
            update={
                "profile_name": "profile_stat_wave",
                "pio_generator": base_config.pio_generator.model_copy(
                    update={"auto_mode": "statistical", "auto_wave_batch_size": 3}
                ),
            }
        )
        st_stat = _populate_state_from_config(uow, cfg_stat, state_name="stat_wave")
        gen_stat = PickingOrderGenerator(cfg_stat.pio_generator)
        stat_orders, stat_cont = gen_stat.generate_wave(uow, st_stat.id, cfg_stat)
        assert stat_cont is True
        assert len(stat_orders) >= 3
        assert st_stat.rng_state_json != "{}"

        # 5. fallback_statistical still works even when generator strategy is ExactOrderStrategy
        cfg_exact_fb = base_config.model_copy(
            update={
                "profile_name": "profile_exact_strat_fb",
                "pio_generator": base_config.pio_generator.model_copy(
                    update={
                        "strategy_name": "exact",
                        "auto_mode": "exact_queue",
                        "exact_wave_queue": queue_waves[:1],
                        "queue_exhausted_behavior": "fallback_statistical",
                        "auto_wave_batch_size": 2,
                    }
                ),
            }
        )
        st_exact_fb = _populate_state_from_config(uow, cfg_exact_fb, state_name="exact_strat_fb")
        gen_exact_fb = PickingOrderGenerator(cfg_exact_fb.pio_generator)
        ex_w1, ex_c1 = gen_exact_fb.generate_wave(uow, st_exact_fb.id, cfg_exact_fb)
        assert ex_c1 is True
        assert [o.total_cases_required for o in ex_w1] == [3]
        assert st_exact_fb.rng_state_json == "{}"

        ex_w2, ex_c2 = gen_exact_fb.generate_wave(uow, st_exact_fb.id, cfg_exact_fb)
        assert ex_c2 is True
        assert len(ex_w2) >= 2
        assert st_exact_fb.rng_state_json != "{}"


def test_statistical_concurrency_lane_packing_duration_and_stagger_gap():
    """Verify duration-packed concurrency lane scheduling and stagger_gap_s in statistical mode."""
    base_config = load_warehouse_config("warehouse_sim/config/default_warehouse.yaml")
    db = DatabaseManager("sqlite:///:memory:")
    db.create_db_and_tables()

    with db.unit_of_work() as uow:
        cfg_no_gap = base_config.model_copy(update={"profile_name": "conc_stat_no_gap"})
        cfg_with_gap = base_config.model_copy(update={"profile_name": "conc_stat_with_gap"})
        st_no_gap = _populate_state_from_config(uow, cfg_no_gap, state_name="no_gap", master_seed=42)
        st_with_gap = _populate_state_from_config(uow, cfg_with_gap, state_name="with_gap", master_seed=42)
        st_no_gap.sim_time = 50.0
        st_with_gap.sim_time = 50.0
        uow.states.save(st_no_gap)
        uow.states.save(st_with_gap)

        gen_no_gap = PickingOrderGenerator(cfg_no_gap.pio_generator)
        orders_no_gap = gen_no_gap.generate_and_persist(
            uow,
            st_no_gap.id,
            cfg_no_gap,
            batch_size=5,
            max_concurrent_orders=2,
            stagger_gap_s=0.0,
        )
        assert len(orders_no_gap) >= 5

        base_start = round(50.0 + cfg_no_gap.pio_generator.planned_start_lead_time_s, 6)
        assert base_start == 650.0
        assert orders_no_gap[0].planned_start_time == 650.0
        assert orders_no_gap[1].planned_start_time == 650.0
        assert orders_no_gap[2].planned_start_time == min(
            orders_no_gap[0].planned_finish_time,
            orders_no_gap[1].planned_finish_time,
        )

        lanes = [(base_start, False), (base_start, False)]
        for order in orders_no_gap:
            lane_idx = min(range(2), key=lambda idx: (lanes[idx][0], idx))
            avail_t, has_assigned = lanes[lane_idx]
            expected_start = base_start if not has_assigned else round(avail_t + 0.0, 6)
            expected_finish = round(expected_start + order.estimated_duration, 6)
            assert order.planned_start_time == expected_start
            assert order.planned_finish_time == expected_finish
            assert round(order.latest_finish_time - order.planned_finish_time, 6) == (
                cfg_no_gap.pio_generator.staging_slack_time_s
            )
            lanes[lane_idx] = (expected_finish, True)

        gen_with_gap = PickingOrderGenerator(cfg_with_gap.pio_generator)
        orders_with_gap = gen_with_gap.generate_and_persist(
            uow,
            st_with_gap.id,
            cfg_with_gap,
            batch_size=5,
            max_concurrent_orders=2,
            stagger_gap_s=30.0,
        )
        assert len(orders_with_gap) == len(orders_no_gap)
        assert orders_with_gap[0].planned_start_time == 650.0
        assert orders_with_gap[1].planned_start_time == 650.0
        assert orders_with_gap[2].planned_start_time == round(
            min(orders_with_gap[0].planned_finish_time, orders_with_gap[1].planned_finish_time) + 30.0,
            6,
        )

        lanes_gap = [(base_start, False), (base_start, False)]
        for order in orders_with_gap:
            lane_idx = min(range(2), key=lambda idx: (lanes_gap[idx][0], idx))
            avail_t, has_assigned = lanes_gap[lane_idx]
            expected_start = base_start if not has_assigned else round(avail_t + 30.0, 6)
            expected_finish = round(expected_start + order.estimated_duration, 6)
            assert order.planned_start_time == expected_start
            assert order.planned_finish_time == expected_finish
            assert round(order.latest_finish_time - order.planned_finish_time, 6) == (
                cfg_with_gap.pio_generator.staging_slack_time_s
            )
            lanes_gap[lane_idx] = (expected_finish, True)

        events = [
            json.loads(e.payload_json)
            for e in uow.states.get_events(st_with_gap.id)
            if e.event_type == "PIO_BATCH_GENERATED"
        ]
        assert len(events) == 1
        assert events[0]["max_concurrent_orders"] == 2
        assert events[0]["stagger_gap_s"] == 30.0


def test_statistical_concurrency_prng_bit_for_bit_invariance():
    """Verify concurrency lane scheduling preserves PCG64 state and sampled SKUs/cases bit-for-bit."""
    base_config = load_warehouse_config("warehouse_sim/config/default_warehouse.yaml")
    db = DatabaseManager("sqlite:///:memory:")
    db.create_db_and_tables()

    with db.unit_of_work() as uow:
        cfg_legacy = base_config.model_copy(update={"profile_name": "prng_legacy"})
        cfg_stagger = base_config.model_copy(update={"profile_name": "prng_stagger"})
        cfg_legacy_noop = base_config.model_copy(update={"profile_name": "prng_legacy_noop"})

        st_legacy = _populate_state_from_config(uow, cfg_legacy, state_name="legacy", master_seed=42)
        st_stagger = _populate_state_from_config(uow, cfg_stagger, state_name="stagger", master_seed=42)
        st_noop = _populate_state_from_config(uow, cfg_legacy_noop, state_name="noop", master_seed=42)

        gen_legacy = PickingOrderGenerator(cfg_legacy.pio_generator)
        gen_stagger = PickingOrderGenerator(cfg_stagger.pio_generator)
        gen_noop = PickingOrderGenerator(cfg_legacy_noop.pio_generator)

        legacy_orders = gen_legacy.generate_and_persist(
            uow, st_legacy.id, cfg_legacy, batch_size=6, max_concurrent_orders=None
        )
        stagger_orders = gen_stagger.generate_and_persist(
            uow,
            st_stagger.id,
            cfg_stagger,
            batch_size=6,
            max_concurrent_orders=2,
            stagger_gap_s=15.0,
        )
        noop_orders = gen_noop.generate_and_persist(
            uow,
            st_noop.id,
            cfg_legacy_noop,
            batch_size=6,
            max_concurrent_orders=None,
            stagger_gap_s=0.0,
        )

        legacy_items = {it.id: it.item_number for it in uow.inventory.get_items(st_legacy.id)}
        stagger_items = {it.id: it.item_number for it in uow.inventory.get_items(st_stagger.id)}
        noop_items = {it.id: it.item_number for it in uow.inventory.get_items(st_noop.id)}

        assert [
            [(legacy_items[l.item_id], l.cases_required) for l in o.lines]
            for o in legacy_orders
        ] == [
            [(stagger_items[l.item_id], l.cases_required) for l in o.lines]
            for o in stagger_orders
        ]
        assert [o.estimated_duration for o in legacy_orders] == [
            o.estimated_duration for o in stagger_orders
        ]
        assert st_legacy.rng_state_json == st_stagger.rng_state_json
        assert st_legacy.rng_state_json != "{}"

        # Legacy orders all start at base_start; staggered orders advance lanes after first 2 slots
        base_start = round(0.0 + cfg_legacy.pio_generator.planned_start_lead_time_s, 6)
        assert all(o.planned_start_time == base_start for o in legacy_orders)
        assert stagger_orders[0].planned_start_time == base_start
        assert stagger_orders[1].planned_start_time == base_start
        assert all(o.planned_start_time > base_start for o in stagger_orders[2:])

        # Third un-staggered run with max_concurrent_orders=None omits concurrency keys from event payload
        assert [
            [(noop_items[l.item_id], l.cases_required) for l in o.lines]
            for o in noop_orders
        ] == [
            [(legacy_items[l.item_id], l.cases_required) for l in o.lines]
            for o in legacy_orders
        ]
        noop_events = [
            json.loads(e.payload_json)
            for e in uow.states.get_events(st_noop.id)
            if e.event_type == "PIO_BATCH_GENERATED"
        ]
        assert len(noop_events) == 1
        assert "max_concurrent_orders" not in noop_events[0]
        assert "stagger_gap_s" not in noop_events[0]


def test_exact_concurrency_lanes_explicit_lead_time_overrides_and_cubature_split():
    """Verify exact concurrency scheduling honors pinned lead times and cubature split pallets."""
    base_config = load_warehouse_config("warehouse_sim/config/default_warehouse.yaml")
    db = DatabaseManager("sqlite:///:memory:")
    db.create_db_and_tables()

    exact_specs = [
        # Spec 1: unpinned, custom slack=500.0 -> occupies Lane 0 at base_start=700.0
        ExactOrderSpec(
            lines=[ExactOrderLineSpec(item_number="SKU-1002", cases_needed=12)],
            staging_slack_time_s=500.0,
        ),
        # Spec 2a: explicitly pinned at 0.0 -> must stay at sim_time + 0.0 and not touch Lane 1
        ExactOrderSpec(
            lines=[ExactOrderLineSpec(item_number="SKU-1001", cases_needed=5)],
            planned_start_lead_time_s=0.0,
        ),
        # Spec 2b: explicitly pinned equal to config default (600.0) -> must still not touch Lane 1
        ExactOrderSpec(
            lines=[ExactOrderLineSpec(item_number="SKU-1001", cases_needed=4)],
            planned_start_lead_time_s=600.0,
            staging_slack_time_s=900.0,
        ),
        # Spec 3: 55 cases of SKU-1003 (splits into [48, 7] pallets) -> Lane 1 at 700.0, then Lane 0 at 816+10
        ExactOrderSpec(
            lines=[ExactOrderLineSpec(item_number="SKU-1003", cases_needed=55)],
        ),
    ]

    with db.unit_of_work() as uow:
        cfg = base_config.model_copy(update={"profile_name": "exact_conc"})
        state = _populate_state_from_config(uow, cfg, state_name="exact_conc", master_seed=42)
        state.sim_time = 100.0
        uow.states.save(state)

        rng_before = state.rng_state_json
        gen = PickingOrderGenerator(cfg.pio_generator)
        orders = gen.generate_exact_orders(
            uow,
            state.id,
            cfg,
            exact_specs,
            max_concurrent_orders=2,
            stagger_gap_s=10.0,
        )

        assert state.rng_state_json == rng_before
        assert [o.total_cases_required for o in orders] == [12, 5, 4, 48, 7]

        # default_warehouse: time_per_case_s=8.0, transit_s=20.0, base_start=100+600=700.0
        # Spec 1 (Lane 0): duration=12*8+20=116 -> 700..816, latest=816+500=1316
        assert orders[0].planned_start_time == 700.0
        assert orders[0].estimated_duration == 116.0
        assert orders[0].planned_finish_time == 816.0
        assert orders[0].latest_finish_time == 1316.0

        # Spec 2a (pinned 0.0): duration=5*8+20=60 -> 100..160, latest=1960
        assert orders[1].planned_start_time == 100.0
        assert orders[1].planned_finish_time == 160.0
        assert orders[1].latest_finish_time == 1960.0

        # Spec 2b (pinned 600.0 == default): duration=4*8+20=52 -> 700..752, latest=1652
        assert orders[2].planned_start_time == 700.0
        assert orders[2].planned_finish_time == 752.0
        assert orders[2].latest_finish_time == 1652.0

        # Spec 3 pallet 1 (48 cases -> empty Lane 1 at base_start=700.0): duration=48*8+20=404 -> 700..1104
        assert orders[3].planned_start_time == 700.0
        assert orders[3].estimated_duration == 404.0
        assert orders[3].planned_finish_time == 1104.0
        assert orders[3].latest_finish_time == 2904.0

        # Spec 3 pallet 2 (7 cases -> Lane 0 avail 816 < Lane 1 avail 1104, +10s gap = 826.0): duration=7*8+20=76
        assert orders[4].planned_start_time == 826.0
        assert orders[4].estimated_duration == 76.0
        assert orders[4].planned_finish_time == 902.0
        assert orders[4].latest_finish_time == 2702.0

        events = [
            json.loads(e.payload_json)
            for e in uow.states.get_events(state.id)
            if e.event_type == "PIO_BATCH_GENERATED"
        ]
        assert len(events) == 1
        assert events[0]["mode"] == "exact"
        assert events[0]["max_concurrent_orders"] == 2
        assert events[0]["stagger_gap_s"] == 10.0

        # Also verify generate_and_persist when strategy is ExactOrderStrategy
        cfg_strat = base_config.model_copy(
            update={
                "profile_name": "exact_conc_via_strat",
                "pio_generator": base_config.pio_generator.model_copy(
                    update={"strategy_name": "exact", "exact_orders": exact_specs}
                ),
            }
        )
        state_strat = _populate_state_from_config(uow, cfg_strat, state_name="exact_strat", master_seed=42)
        state_strat.sim_time = 100.0
        uow.states.save(state_strat)
        gen_strat = PickingOrderGenerator(cfg_strat.pio_generator)
        strat_orders = gen_strat.generate_and_persist(
            uow,
            state_strat.id,
            cfg_strat,
            max_concurrent_orders=2,
            stagger_gap_s=10.0,
        )
        assert [
            (o.total_cases_required, o.planned_start_time, o.planned_finish_time, o.latest_finish_time)
            for o in strat_orders
        ] == [
            (o.total_cases_required, o.planned_start_time, o.planned_finish_time, o.latest_finish_time)
            for o in orders
        ]


def test_concurrency_validation_guards_and_generate_wave_unchanged():
    """Verify validation errors for bad concurrency/gap args and invariance of generate_wave()."""
    base_config = load_warehouse_config("warehouse_sim/config/default_warehouse.yaml")
    db = DatabaseManager("sqlite:///:memory:")
    db.create_db_and_tables()

    # Pure validator checks
    assert validate_concurrency_schedule_args(None, None) == (None, 0.0)
    assert validate_concurrency_schedule_args(None, 0.0) == (None, 0.0)
    assert validate_concurrency_schedule_args(3, None) == (3, 0.0)
    assert validate_concurrency_schedule_args(3, 12.5) == (3, 12.5)

    invalid_cases = [
        (0, None),
        (-1, None),
        (True, None),
        (2, -0.5),
        (2, float("nan")),
        (2, float("inf")),
        (2, True),
        (None, 5.0),
    ]
    for max_conc, gap in invalid_cases:
        with pytest.raises(ValueError):
            validate_concurrency_schedule_args(max_conc, gap)

    sample_spec = [ExactOrderSpec(lines=[ExactOrderLineSpec(item_number="SKU-1001", cases_needed=2)])]

    with db.unit_of_work() as uow:
        cfg_val = base_config.model_copy(update={"profile_name": "val_guard"})
        st_val = _populate_state_from_config(uow, cfg_val, state_name="val_guard")
        gen_val = PickingOrderGenerator(cfg_val.pio_generator)

        for max_conc, gap in invalid_cases:
            with pytest.raises(ValueError):
                gen_val.generate_and_persist(
                    uow,
                    st_val.id,
                    cfg_val,
                    batch_size=2,
                    max_concurrent_orders=max_conc,
                    stagger_gap_s=gap,
                )
            with pytest.raises(ValueError):
                gen_val.generate_exact_orders(
                    uow,
                    st_val.id,
                    cfg_val,
                    sample_spec,
                    max_concurrent_orders=max_conc,
                    stagger_gap_s=gap,
                )

        # Ensure failed validation caused zero persisted orders/events
        assert uow.orders.get_picking_orders(st_val.id) == []
        assert uow.states.get_events(st_val.id) == []

        # Verify generate_wave() remains un-staggered in statistical, exact_repeat, and exact_queue
        cfg_stat = base_config.model_copy(
            update={
                "profile_name": "wave_stat_unchanged",
                "pio_generator": base_config.pio_generator.model_copy(
                    update={"auto_mode": "statistical", "auto_wave_batch_size": 4}
                ),
            }
        )
        st_stat = _populate_state_from_config(uow, cfg_stat, state_name="wave_stat")
        stat_orders, _ = PickingOrderGenerator(cfg_stat.pio_generator).generate_wave(
            uow, st_stat.id, cfg_stat
        )
        expected_base = round(st_stat.sim_time + cfg_stat.pio_generator.planned_start_lead_time_s, 6)
        assert len(stat_orders) >= 4
        assert all(o.planned_start_time == expected_base for o in stat_orders)

        wave_specs = [
            ExactOrderSpec(lines=[ExactOrderLineSpec(item_number="SKU-1001", cases_needed=3)]),
            ExactOrderSpec(lines=[ExactOrderLineSpec(item_number="SKU-1002", cases_needed=4)]),
            ExactOrderSpec(lines=[ExactOrderLineSpec(item_number="SKU-2001", cases_needed=5)]),
        ]
        cfg_rep = base_config.model_copy(
            update={
                "profile_name": "wave_rep_unchanged",
                "pio_generator": base_config.pio_generator.model_copy(
                    update={"auto_mode": "exact_repeat", "exact_orders": wave_specs}
                ),
            }
        )
        st_rep = _populate_state_from_config(uow, cfg_rep, state_name="wave_rep")
        rep_orders, _ = PickingOrderGenerator(cfg_rep.pio_generator).generate_wave(
            uow, st_rep.id, cfg_rep
        )
        assert len(rep_orders) == 3
        assert all(o.planned_start_time == expected_base for o in rep_orders)

        cfg_q = base_config.model_copy(
            update={
                "profile_name": "wave_q_unchanged",
                "pio_generator": base_config.pio_generator.model_copy(
                    update={"auto_mode": "exact_queue", "exact_wave_queue": [wave_specs]}
                ),
            }
        )
        st_q = _populate_state_from_config(uow, cfg_q, state_name="wave_q")
        q_orders, _ = PickingOrderGenerator(cfg_q.pio_generator).generate_wave(
            uow, st_q.id, cfg_q
        )
        assert len(q_orders) == 3
        assert all(o.planned_start_time == expected_base for o in q_orders)
