"""Unit tests for the PIO generator subsystem."""

import json
from uuid import UUID, uuid4

import numpy as np
import pytest

from warehouse_sim.src.config_schema import PIOGeneratorConfig, WarehouseConfig, load_warehouse_config
from warehouse_sim.src.database import DatabaseManager, UnitOfWork
from warehouse_sim.src.generators.pio_generator import (
    ABCVelocityWeightedStrategy,
    BasePIOGenerationStrategy,
    PIOGenerationContext,
    PIOStrategyRegistry,
    PickingOrderGenerator,
    StatisticalMultiSKUStrategy,
    sample_distribution,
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
