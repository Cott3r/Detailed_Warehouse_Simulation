"""Unit tests for external/procedural SKU catalog schema, generator, and file loading."""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from warehouse_sim.src import item_catalog
from warehouse_sim.src.item_catalog import (
    ConfigValidationError,
    IntRangeSpec,
    ItemArchetypeSpec,
    ItemCatalogEntry,
    ItemCatalogFileSpec,
    NonNegativeIntRange,
    NonNegativeIntRangeSpec,
    PKVConfig,
    PositiveFloatRangeSpec,
    PositiveIntRange,
    PositiveIntRangeSpec,
    ProceduralCatalogConfig,
    allocate_archetype_counts,
    generate_procedural_items,
    load_item_catalog_file,
    resolve_catalog_path,
    yaml_safe_dump_fast,
    yaml_safe_load_fast,
)


def _base_archetype(**overrides) -> dict:
    payload = {
        "code": "STD",
        "name_prefix": "Standard Item",
        "abc_class": "B",
        "weight_kg_per_case": [2.0, 6.0],
        "case_length_m": [0.25, 0.40],
        "case_width_m": [0.20, 0.30],
        "case_height_m": [0.15, 0.25],
        "layers_per_pallet": [4, 7],
        "cases_per_layer": [8, 12],
        "initial_high_bay_pallets": [10, 20],
    }
    payload.update(overrides)
    return payload


# ---------------------------------------------------------------------
# 1. Range parsing & validation
# ---------------------------------------------------------------------


def test_range_specs_accept_scalar_sequence_and_dict():
    f_scalar = PositiveFloatRangeSpec.model_validate(2.5)
    f_list = PositiveFloatRangeSpec.model_validate([1.5, 4.5])
    f_tuple = PositiveFloatRangeSpec.model_validate((1.25, 2.75))
    f_dict = PositiveFloatRangeSpec.model_validate({"min": 0.2, "max": 0.8})

    assert (f_scalar.min, f_scalar.max) == (2.5, 2.5)
    assert (f_list.min, f_list.max) == (1.5, 4.5)
    assert (f_tuple.min, f_tuple.max) == (1.25, 2.75)
    assert (f_dict.min, f_dict.max) == (0.2, 0.8)

    i_scalar = IntRangeSpec.model_validate(-3)
    i_pos = PositiveIntRange.model_validate([2, 8])
    i_nonneg = NonNegativeIntRange.model_validate({"min": 0, "max": 10})

    assert (i_scalar.min, i_scalar.max) == (-3, -3)
    assert (i_pos.min, i_pos.max) == (2, 8)
    assert isinstance(i_pos, PositiveIntRangeSpec)
    assert (i_nonneg.min, i_nonneg.max) == (0, 10)
    assert isinstance(i_nonneg, NonNegativeIntRangeSpec)


@pytest.mark.parametrize(
    "model_cls,bad_value",
    [
        (PositiveFloatRangeSpec, 0.0),
        (PositiveFloatRangeSpec, -1.0),
        (PositiveFloatRangeSpec, [3.0, 2.0]),
        (PositiveFloatRangeSpec, [0.5]),
        (PositiveFloatRangeSpec, [0.5, 1.0, 2.0]),
        (PositiveFloatRangeSpec, True),
        (PositiveFloatRangeSpec, [True, 2.0]),
        (PositiveFloatRangeSpec, {"min": 1.0, "max": False}),
        (IntRangeSpec, True),
        (IntRangeSpec, False),
        (IntRangeSpec, [True, 3]),
        (IntRangeSpec, [1, False]),
        (IntRangeSpec, {"min": False, "max": 5}),
        (IntRangeSpec, [5, 2]),
        (IntRangeSpec, [1]),
        (IntRangeSpec, [1, 2, 3]),
        (IntRangeSpec, 1.5),
        (PositiveIntRangeSpec, 0),
        (PositiveIntRangeSpec, -1),
        (PositiveIntRangeSpec, [0, 4]),
        (NonNegativeIntRangeSpec, -1),
        (NonNegativeIntRangeSpec, [-2, 3]),
    ],
)
def test_range_specs_reject_invalid_bounds_and_booleans(model_cls, bad_value):
    with pytest.raises(ValidationError):
        model_cls.model_validate(bad_value)


def test_archetype_rejects_blank_fields_and_conflicting_options():
    with pytest.raises(ValidationError):
        ItemArchetypeSpec.model_validate(_base_archetype(code="   "))

    with pytest.raises(ValidationError):
        ItemArchetypeSpec.model_validate(_base_archetype(name_prefix="  "))

    with pytest.raises(ValidationError, match="Cannot set both 'count' and 'share_weight'"):
        ItemArchetypeSpec.model_validate(_base_archetype(count=100, share_weight=2.0))

    with pytest.raises(ValidationError, match="Cannot set both 'count' and 'share_weight'"):
        ItemArchetypeSpec.model_validate(_base_archetype(count=100, share_weight=1.0))

    with pytest.raises(ValidationError, match="robot_depalletizable_prob"):
        ItemArchetypeSpec.model_validate(
            _base_archetype(robot_depalletizable=True, robot_depalletizable_prob=0.5)
        )

    with pytest.raises(ValidationError, match="robot_depalletizable_prob"):
        ItemArchetypeSpec.model_validate(
            _base_archetype(robot_depalletizable=None, robot_depalletizable_prob=0.5)
        )


# ---------------------------------------------------------------------
# 2. Hamilton largest-remainder apportionment & config validation
# ---------------------------------------------------------------------


@pytest.mark.parametrize("total_skus", [10000, 10007])
def test_allocate_archetype_counts_hamilton_5_weights(total_skus: int):
    weights = [0.21, 0.29, 0.19, 0.17, 0.14]
    spec = ProceduralCatalogConfig(
        total_skus=total_skus,
        archetypes=[
            _base_archetype(code=f"A{i}", name_prefix=f"Arch {i}", share_weight=w)
            for i, w in enumerate(weights)
        ],
    )
    counts = allocate_archetype_counts(spec)
    assert len(counts) == 5
    assert sum(counts) == total_skus
    assert all(c >= 0 for c in counts)

    expected_exact = [total_skus * w / sum(weights) for w in weights]
    for count, exact in zip(counts, expected_exact):
        assert count in (int(exact), int(exact) + 1)


def test_allocate_archetype_counts_mixed_fixed_and_weighted():
    spec = ProceduralCatalogConfig(
        total_skus=1000,
        archetypes=[
            _base_archetype(code="FIXED", name_prefix="Fixed", count=250),
            _base_archetype(code="W1", name_prefix="Weighted 1", share_weight=1.0),
            _base_archetype(code="W2", name_prefix="Weighted 2", share_weight=2.0),
        ],
    )
    counts = allocate_archetype_counts(spec)
    assert counts == [250, 250, 500]
    assert sum(counts) == 1000


def test_procedural_config_rejects_invalid_counts_and_duplicate_codes():
    with pytest.raises(ValidationError, match="Duplicate archetype code"):
        ProceduralCatalogConfig(
            total_skus=10,
            archetypes=[
                _base_archetype(code="DUP", name_prefix="First"),
                _base_archetype(code="DUP", name_prefix="Second"),
            ],
        )

    with pytest.raises(ValidationError, match="exceeds total_skus"):
        ProceduralCatalogConfig(
            total_skus=100,
            archetypes=[
                _base_archetype(code="A", name_prefix="A", count=60),
                _base_archetype(code="B", name_prefix="B", count=50),
            ],
        )

    with pytest.raises(ValidationError, match="must equal total_skus"):
        ProceduralCatalogConfig(
            total_skus=100,
            archetypes=[
                _base_archetype(code="A", name_prefix="A", count=40),
                _base_archetype(code="B", name_prefix="B", count=40),
            ],
        )


# ---------------------------------------------------------------------
# 3. Deterministic 10,000+ SKU generation & budget / probability modes
# ---------------------------------------------------------------------


def test_generate_procedural_items_10000_and_12500_determinism():
    archetypes = [
        _base_archetype(
            code="A_FAST",
            name_prefix="Fast Mover",
            abc_class="A",
            share_weight=0.20,
            robot_depalletizable_prob=0.90,
        ),
        _base_archetype(
            code="B_MED",
            name_prefix="Medium Mover",
            abc_class="B",
            share_weight=0.30,
            robot_depalletizable=True,
        ),
        _base_archetype(
            code="C_SLOW",
            name_prefix="Slow Mover",
            abc_class="C",
            share_weight=0.50,
            robot_depalletizable=None,
        ),
    ]

    spec_10k = ProceduralCatalogConfig(seed=1337, total_skus=10000, archetypes=archetypes)
    items_a = generate_procedural_items(spec_10k)
    items_b = generate_procedural_items(spec_10k)

    assert len(items_a) == 10000
    assert items_a == items_b
    assert items_a[0].item_number == "SKU-00001"
    assert items_a[-1].item_number == "SKU-10000"
    item_numbers = [item.item_number for item in items_a]
    assert len(set(item_numbers)) == 10000
    assert item_numbers == sorted(item_numbers)
    assert all(isinstance(item, ItemCatalogEntry) for item in items_a)
    assert all(item.default_pkv_code == item.packaging_versions[0].version_code for item in items_a)
    assert all(item.name.startswith(("Fast Mover ", "Medium Mover ", "Slow Mover ")) for item in items_a)

    spec_diff_seed = spec_10k.model_copy(update={"seed": 9999})
    items_diff = generate_procedural_items(spec_diff_seed)
    assert items_diff != items_a

    spec_12500 = spec_10k.model_copy(update={"total_skus": 12500})
    items_12500 = generate_procedural_items(spec_12500)
    assert len(items_12500) == 12500
    assert items_12500[0].item_number == "SKU-00001"
    assert items_12500[-1].item_number == "SKU-12500"
    nums_12500 = [item.item_number for item in items_12500]
    assert len(set(nums_12500)) == 12500
    assert nums_12500 == sorted(nums_12500)


def test_generate_procedural_items_widens_zero_pad_above_99999():
    spec = ProceduralCatalogConfig(
        seed=7,
        total_skus=10,
        start_index=99995,
        sku_zero_pad=5,
        archetypes=[_base_archetype(weight_kg_per_case=3.0, case_length_m=0.3, case_width_m=0.2, case_height_m=0.15, layers_per_pallet=5, cases_per_layer=8)],
    )
    items = generate_procedural_items(spec)
    numbers = [item.item_number for item in items]
    assert numbers[0] == "SKU-099995"
    assert numbers[-1] == "SKU-100004"
    assert numbers == sorted(numbers)


def test_reserve_budget_cap_and_probability_modes():
    spec_zero_prob = ProceduralCatalogConfig(
        seed=11,
        total_skus=50,
        max_total_initial_reserve_cases=500,
        archetypes=[
            _base_archetype(
                initial_picking_reserve_cases=[3, 8],
                initial_picking_reserve_prob=0.0,
            )
        ],
    )
    items_zero = generate_procedural_items(spec_zero_prob)
    assert sum(it.initial_picking_reserve_cases for it in items_zero) == 0

    spec_half_prob_capped = ProceduralCatalogConfig(
        seed=11,
        total_skus=200,
        max_total_initial_reserve_cases=120,
        archetypes=[
            _base_archetype(
                initial_picking_reserve_cases=[4, 8],
                initial_picking_reserve_prob=0.5,
            )
        ],
    )
    items_half = generate_procedural_items(spec_half_prob_capped)
    reserves_half = [it.initial_picking_reserve_cases for it in items_half]
    assert sum(reserves_half) <= 120
    assert sum(reserves_half) > 0
    assert any(r == 0 for r in reserves_half)
    assert any(r > 0 for r in reserves_half)

    spec_full_prob_capped = ProceduralCatalogConfig(
        seed=11,
        total_skus=100,
        max_total_initial_reserve_cases=55,
        archetypes=[
            _base_archetype(
                initial_picking_reserve_cases=[5, 5],
                initial_picking_reserve_prob=1.0,
            )
        ],
    )
    items_full = generate_procedural_items(spec_full_prob_capped)
    reserves_full = [it.initial_picking_reserve_cases for it in items_full]
    assert sum(reserves_full) == 55
    assert reserves_full[:11] == [5] * 11
    assert all(r == 0 for r in reserves_full[11:])


def test_robot_depalletizable_fixed_and_probabilistic_modes():
    spec = ProceduralCatalogConfig(
        seed=23,
        total_skus=160,
        archetypes=[
            _base_archetype(code="T", name_prefix="True", count=20, robot_depalletizable=True),
            _base_archetype(code="F", name_prefix="False", count=20, robot_depalletizable=False),
            _base_archetype(code="N", name_prefix="None", count=20, robot_depalletizable=None),
            _base_archetype(code="P", name_prefix="Prob", count=100, robot_depalletizable_prob=0.5),
        ],
    )
    items = generate_procedural_items(spec)
    assert all(it.packaging_versions[0].robot_depalletizable is True for it in items[:20])
    assert all(it.packaging_versions[0].robot_depalletizable is False for it in items[20:40])
    assert all(it.packaging_versions[0].robot_depalletizable is None for it in items[40:60])

    prob_flags = [it.packaging_versions[0].robot_depalletizable for it in items[60:]]
    assert all(isinstance(flag, bool) for flag in prob_flags)
    assert any(flag is True for flag in prob_flags)
    assert any(flag is False for flag in prob_flags)


# ---------------------------------------------------------------------
# 4. ItemCatalogFileSpec, YAML helpers, and path resolution
# ---------------------------------------------------------------------


def test_explicit_and_procedural_catalog_yaml_files(tmp_path: Path):
    explicit_doc = {
        "catalog_name": "explicit_sample",
        "description": "Explicit 2-SKU catalog",
        "items": [
            {
                "item_number": "SKU-001",
                "name": "Widget A",
                "weight_kg_per_case": 4.2,
                "abc_class": "A",
                "initial_high_bay_pallets": 12,
                "initial_picking_reserve_cases": 5,
                "default_pkv_code": "PKV-001-A",
                "packaging_versions": [
                    {
                        "version_code": "PKV-001-A",
                        "layers_per_pallet": 5,
                        "cases_per_layer": 8,
                        "case_length_m": 0.3,
                        "case_width_m": 0.2,
                        "case_height_m": 0.15,
                    }
                ],
            }
        ],
    }
    explicit_path = tmp_path / "explicit.yaml"
    explicit_path.write_text(yaml_safe_dump_fast(explicit_doc), encoding="utf-8")

    loaded_explicit = load_item_catalog_file(explicit_path)
    items_exp, proc_exp = loaded_explicit.resolve_items()
    assert proc_exp is None
    assert len(items_exp) == 1
    assert isinstance(items_exp[0], ItemCatalogEntry)
    assert isinstance(items_exp[0].packaging_versions[0], PKVConfig)
    assert items_exp[0].item_number == "SKU-001"
    assert items_exp[0].packaging_versions[0].case_volume_m3 == 0.009

    procedural_doc = {
        "catalog_name": "proc_10k",
        "procedural": {
            "seed": 42,
            "total_skus": 10000,
            "archetypes": [_base_archetype()],
        },
    }
    procedural_path = tmp_path / "procedural.yaml"
    procedural_path.write_text(yaml_safe_dump_fast(procedural_doc), encoding="utf-8")

    loaded_proc = load_item_catalog_file(procedural_path)
    items_proc, proc_cfg = loaded_proc.resolve_items()
    assert proc_cfg is not None
    assert proc_cfg.total_skus == 10000
    assert len(items_proc) == 10000
    assert yaml_safe_load_fast(yaml_safe_dump_fast({"k": [1, 2]})) == {"k": [1, 2]}


def test_item_catalog_file_spec_rejects_invalid_modes_and_non_dict(tmp_path: Path):
    with pytest.raises(ValidationError, match="must not be empty"):
        ItemCatalogFileSpec.model_validate({"items": []})

    with pytest.raises(ValidationError, match="cannot define both"):
        ItemCatalogFileSpec.model_validate(
            {
                "items": [
                    {
                        "item_number": "SKU-1",
                        "name": "Item 1",
                        "weight_kg_per_case": 2.0,
                        "default_pkv_code": "PKV-1",
                        "packaging_versions": [
                            {
                                "version_code": "PKV-1",
                                "layers_per_pallet": 4,
                                "cases_per_layer": 8,
                                "case_length_m": 0.3,
                                "case_width_m": 0.2,
                                "case_height_m": 0.15,
                            }
                        ],
                    }
                ],
                "procedural": {
                    "total_skus": 5,
                    "archetypes": [_base_archetype()],
                },
            }
        )

    with pytest.raises(ValidationError, match="either 'items' or 'procedural'"):
        ItemCatalogFileSpec.model_validate({"catalog_name": "empty_spec"})

    bad_yaml = tmp_path / "not_a_dict.yaml"
    bad_yaml.write_text("- item1\n- item2\n", encoding="utf-8")
    with pytest.raises(ConfigValidationError, match="expected a dictionary"):
        load_item_catalog_file(bad_yaml)


def test_resolve_catalog_path_priority_and_errors(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    base_dir = tmp_path / "profile_dir"
    fallback_dir = tmp_path / "default_config_dir"
    cwd_dir = tmp_path / "cwd_dir"

    (base_dir / "catalogs").mkdir(parents=True)
    (fallback_dir / "catalogs").mkdir(parents=True)
    (cwd_dir / "catalogs").mkdir(parents=True)

    base_file = base_dir / "catalogs" / "shared.yaml"
    fallback_file = fallback_dir / "catalogs" / "shared.yaml"
    fallback_only = fallback_dir / "catalogs" / "only_default.yaml"
    cwd_file = cwd_dir / "catalogs" / "cwd_only.yaml"

    base_file.write_text("base", encoding="utf-8")
    fallback_file.write_text("fallback", encoding="utf-8")
    fallback_only.write_text("fallback_only", encoding="utf-8")
    cwd_file.write_text("cwd", encoding="utf-8")

    monkeypatch.setattr(item_catalog, "DEFAULT_CONFIG_DIR", fallback_dir)
    monkeypatch.chdir(cwd_dir)

    # base_dir takes priority over DEFAULT_CONFIG_DIR and CWD
    assert resolve_catalog_path("catalogs/shared.yaml", base_dir=base_dir) == base_file.resolve()

    # Falls back to DEFAULT_CONFIG_DIR when absent in base_dir
    assert resolve_catalog_path("catalogs/only_default.yaml", base_dir=base_dir) == fallback_only.resolve()

    # When base_dir is specified, CWD is NOT searched
    with pytest.raises(FileNotFoundError):
        resolve_catalog_path("catalogs/cwd_only.yaml", base_dir=base_dir)

    # When base_dir is None, CWD is checked before DEFAULT_CONFIG_DIR
    assert resolve_catalog_path("catalogs/cwd_only.yaml", base_dir=None) == cwd_file.resolve()
    assert resolve_catalog_path("catalogs/only_default.yaml", base_dir=None) == fallback_only.resolve()

    # Missing file and empty path raise FileNotFoundError
    with pytest.raises(FileNotFoundError):
        resolve_catalog_path("catalogs/does_not_exist.yaml", base_dir=base_dir)

    with pytest.raises(FileNotFoundError):
        resolve_catalog_path("   ", base_dir=base_dir)
