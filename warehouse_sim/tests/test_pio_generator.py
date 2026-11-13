"""Unit tests for the PIO generator subsystem."""

import json
from uuid import UUID, uuid4

import numpy as np
import pytest

from warehouse_sim.src.config_schema import PIOGeneratorConfig
from warehouse_sim.src.generators.pio_generator import (
    BasePIOGenerationStrategy,
    PIOGenerationContext,
    PIOStrategyRegistry,
    StatisticalMultiSKUStrategy,
    sample_distribution,
)
from warehouse_sim.src.models import (
    IncompatibleCubatureError,
    Item,
    LoadingAid,
    LoadingAidType,
    LoadingUnitCubature,
    PackagingVersion,
    PickingOrder,
    PickingOrderLine,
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
