# Ranged Precision Weapon Design

## Overview

A precision single-target weapon that hits the **closest enemy cell** with all damage focused there. Like a sniper rifle or bullet — no area-of-effect, just one cell at a time.

## Why a Separate System?

The targeting logic is fundamentally different from [`MeleeWeaponSystem`](src/tpgd/systems.py:330):

| Aspect | Melee (AoE) | Ranged (Precision) |
|---|---|---|
| Target selection | All tracks in arc, all bins in range | Single closest cell |
| Damage distribution | Split proportionally across targetable mass | All damage to one cell |
| Search pattern | Iterate all active tracks + bins | Search inside-out, stop at first mass |
| Arc support | Yes (`arc_degrees`) | No (always hits closest track) |

A separate system avoids branching and keeps both clean.

## New Component: `RangedWeaponComponent`

```python
@dataclass
class RangedWeaponComponent(Component):
    """A precision weapon that hits the closest enemy cell.

    Unlike MeleeWeaponSystem (AoE), this weapon finds the single closest
    cell with enemy mass and applies all damage to it. Search order:
    center mass first, then ring bin 0 (all tracks), then ring bin 1, etc.

    Attributes:
        name: Weapon name.
        range: Maximum attack range in meters (default 20.0).
        damage_per_second: Base DPS (default 50.0).
    """
    name: str = "ranged"
    range: float = 20.0
    damage_per_second: float = 50.0
```

No `arc_degrees` — it always hits the closest track.

## New System: `RangedWeaponSystem`

```python
class RangedWeaponSystem(System):
    """A precision weapon that hits the closest enemy cell."""

    def execute(self, world, dt):
        weapons = world.get_components(RangedWeaponComponent)
        if not weapons:
            return
        grids = world.get_components(TPGDGrid)
        if not grids:
            return
        for weapon in weapons:
            self._apply_precision_damage(weapon, grids, dt)

    def _find_closest_cell(self, weapon_range, grids):
        """Find the closest cell with mass within range.

        Search order (inside-out):
        1. Center mass (radius 0) — if range > 0
        2. Ring bin 0 (radius 2m) — across all tracks, all grids
        3. Ring bin 1 (radius 6m) — across all tracks, all grids
        4. ... until range is exceeded

        Returns (grid, track, bin_index, is_center) or None.
        """
        # 1. Check center mass first (closest possible)
        if weapon_range > 0:
            for grid in grids:
                if grid.center_mass > 0:
                    return (grid, None, None, True)

        # 2. Check ring bins from inside out
        bin_width = grids[0].bin_width
        center_radius = bin_width / 2.0

        for b in range(grids[0].num_ring_bins):
            inner_radius = center_radius + b * bin_width
            if weapon_range <= inner_radius:
                break  # Beyond range

            for grid in grids:
                for t in range(grid.num_tracks):
                    if grid.cells[t, b] > 0:
                        return (grid, t, b, False)

        return None

    def _apply_precision_damage(self, weapon, grids, dt):
        total_damage = weapon.damage_per_second * dt
        if total_damage < 1e-12:
            return

        target = self._find_closest_cell(weapon.range, grids)
        if target is None:
            return

        grid, track, bin_idx, is_center = target

        if is_center:
            dmg = min(total_damage, grid.center_mass)
            grid.center_mass -= dmg
        else:
            dmg = min(total_damage, grid.cells[track, bin_idx])
            grid.cells[track, bin_idx] -= dmg
```

### Search Order Visualization

```
Center (radius 0) → Ring Bin 0 (radius 2m) → Ring Bin 1 (radius 6m) → ...
     │                    │                          │
     ▼                    ▼                          ▼
  Check all            Check all tracks            Check all tracks
  grids for            in all grids for            in all grids for
  center_mass          cells[t, 0] > 0             cells[t, 1] > 0
```

The search stops at the **first** cell with mass > 0, and all `damage_per_second * dt` is applied to that single cell.

## Test Plan

| Test | Description |
|---|---|
| `test_hits_center_mass` | Center mass is closest, should be hit first |
| `test_hits_ring_bin0_when_center_empty` | No center mass, hits ring bin 0 |
| `test_hits_closest_track` | Multiple tracks with mass, hits closest one |
| `test_no_damage_when_out_of_range` | Mass exists but beyond weapon range |
| `test_damage_scales_with_dt` | Damage scales linearly with dt |
| `test_no_weapon_no_effect` | Without RangedWeaponComponent, nothing happens |
| `test_multiple_weapons_stack` | Multiple RangedWeaponComponents each fire |
| `test_range_affects_bin_reach` | Longer range can hit deeper bins |
| `test_prefers_center_over_ring` | Center mass present, ring also has mass → center hit |

## Files to Modify

1. [`src/tpgd/components.py`](src/tpgd/components.py) — Add `RangedWeaponComponent`
2. [`src/tpgd/systems.py`](src/tpgd/systems.py) — Add `RangedWeaponSystem`
3. [`src/tpgd/__init__.py`](src/tpgd/__init__.py) — Export new component and system
4. [`tests/test_tpgd.py`](tests/test_tpgd.py) — Add `TestRangedWeaponSystem` class
5. [`main.py`](main.py) — Optionally add a ranged weapon to the demo
