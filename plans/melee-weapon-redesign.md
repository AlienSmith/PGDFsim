# Melee Weapon Redesign: Proper Range-to-Bin Mapping

## Problem

The current [`MeleeWeaponSystem`](src/tpgd/systems.py:330) has two issues:

1. **Limited range mapping** — Only hits center (bin 0) and ring bin 1. A weapon with `range=12.0` behaves identically to `range=4.0` since both cover center + ring bin 1 fully.
2. **Damage split across archetypes** — Damage is split proportionally by total mass across archetypes, then applied uniformly across all tracks. This means a single enemy in one track takes the same damage as if all 12 tracks were full.

## Design

### 1. [`WeaponComponent`](src/tpgd/components.py:169) — Add `arc_degrees`

```python
@dataclass
class WeaponComponent(Component):
    name: str = "melee"
    range: float = 4.0          # Attack radius in meters
    damage_per_second: float = 50.0
    arc_degrees: float = 360.0  # Angular arc of the attack (360 = full circle)
```

- `arc_degrees` defaults to 360° (full AoE circle) since user said "aoe first"
- Future: can be narrowed for directional weapons (e.g., 90° cone)

### 2. [`MeleeWeaponSystem`](src/tpgd/systems.py:330) — Per-track damage with proper bin coverage

**New algorithm:**

```
For each weapon:
  1. Calculate which radial bins are within weapon.range
     - Bin 0 (center, radius 0 to bin_width/2): covered if range > 0
     - Ring bin k (inner=bin_width/2 + k*bin_width, outer=bin_width/2 + (k+1)*bin_width):
       covered if range > inner_radius
     - Coverage fraction = min(1.0, (range - inner_radius) / bin_width)
  
  2. For each track t (0 to num_tracks-1):
     - Calculate targetable mass in this track:
       track_mass = center_mass / num_tracks  (center distributed evenly)
       for each ring bin b within range:
         track_mass += cells[t, b] * coverage[b]
     
  3. Total targetable mass = sum of all track_mass values
  
  4. If total_targetable == 0, skip
  
  5. Total damage = weapon.damage_per_second * dt
  
  6. For each track t:
     - track_damage = total_damage * (track_mass / total_targetable)
     - Apply damage from inside out:
       a. Damage center_mass first (center_mass / num_tracks portion)
       b. Then ring bin 0, then ring bin 1, etc.
```

**Key differences from current:**
- Range properly maps to all bins, not just center + ring bin 1
- Damage is distributed per-track based on mass concentration, not per-archetype
- A track with more mass takes more damage (natural focus fire)
- Center mass is distributed evenly across tracks for targeting purposes

### 3. Bin coverage calculation

```
bin_width = 4.0 (default)
center_radius = bin_width / 2 = 2.0

Bin 0 (center):  radius 0 to 2.0m     → covered if range > 0
Bin 1 (ring 0):  radius 2.0 to 6.0m   → inner=2.0, coverage = min(1.0, (range-2.0)/4.0)
Bin 2 (ring 1):  radius 6.0 to 10.0m  → inner=6.0, coverage = min(1.0, (range-6.0)/4.0)
Bin 3 (ring 2):  radius 10.0 to 14.0m → inner=10.0, coverage = min(1.0, (range-10.0)/4.0)
Bin 4 (ring 3):  radius 14.0 to 18.0m → inner=14.0, coverage = min(1.0, (range-14.0)/4.0)
```

### 4. Damage application per track

For each track, damage is applied from inside out:
1. Center mass first: `damage_to_center = min(track_damage, center_mass / num_tracks)`
2. Then ring bin 0: `damage_to_ring0 = min(remaining, cells[t, 0] * coverage[0])`
3. Then ring bin 1: `damage_to_ring1 = min(remaining, cells[t, 1] * coverage[1])`
4. Etc.

### 5. Test updates

Update [`TestMeleeWeaponSystem`](tests/test_tpgd.py:288) tests:

| Test | What it verifies |
|------|-----------------|
| `test_damages_center_mass` | Center mass damaged, distributed across tracks |
| `test_damages_ring_bins` | Ring bins within range are damaged |
| `test_range_affects_bin_coverage` | range=8.0 hits more bins than range=4.0 |
| `test_damage_proportional_to_track_mass` | Track with more mass takes more damage |
| `test_no_damage_when_no_mass_in_range` | No mass → no damage |
| `test_damage_scales_with_dt` | Double dt = double damage |
| `test_no_weapon_no_effect` | No weapon → no damage |
| `test_center_mass_absorbed_first` | Center damaged before ring bins |
| `test_multiple_weapons_stack` | Multiple weapons each apply damage |
| `test_arc_limits_tracks` | arc_degrees=90 only hits 3 adjacent tracks |
| `test_full_coverage_all_bins` | range=20.0 covers all bins fully |

### 6. Files to modify

| File | Changes |
|------|---------|
| [`src/tpgd/components.py`](src/tpgd/components.py:169) | Add `arc_degrees: float = 360.0` to WeaponComponent |
| [`src/tpgd/systems.py`](src/tpgd/systems.py:330) | Rewrite MeleeWeaponSystem with per-track damage + proper bin coverage |
| [`tests/test_tpgd.py`](tests/test_tpgd.py:288) | Update TestMeleeWeaponSystem tests |
