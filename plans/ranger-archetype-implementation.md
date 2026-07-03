# Ranger Archetype Implementation Plan

## Overview

The Ranger (Shotgun Guy) is a ranged enemy archetype that damages the player from a distance. Unlike normal enemies that only deal damage when their mass reaches `center_mass`, the Ranger can attack from outer radial bins at lower DPS. Additionally, once a Ranger track has mass "in position" (within its attack range), that track stops receiving inflow — the Ranger is set up and doesn't need reinforcements.

This plan also creates a `ContactDamageSystem` to make the existing `contact_damage` field on `EnemyArchetype` actually functional (currently no system reads it).

---

## Changes

### 1. [`src/tpgd/archetype.py`](src/tpgd/archetype.py) — Add ranged fields

Add two new fields to `EnemyArchetype`:

```python
ranged_damage: float = 0.0     # DPS dealt from range (0 = melee-only)
ranged_range_bins: int = 0     # How many ring bins the ranged attack covers from outer edge inward
                                # e.g., 3 = bins 1,2,3 (2m to 14m)
                                # 0 = no ranged attack
```

Update `__repr__` to include new fields.

### 2. [`src/tpgd/systems.py`](src/tpgd/systems.py) — Add 2 new systems + modify InflowSystem

#### 2a. Modify `InflowSystem.execute()` — Per-track inflow suppression

For grids where `ranged_damage > 0` and `ranged_range_bins > 0`:
- Instead of uniform distribution across all tracks, check each track individually
- If a track has mass in any of the `ranged_range_bins` (bins 0..ranged_range_bins-1 in the cells array), skip inflow for that track
- The skipped inflow is **lost** (not redistributed)
- Tracks without mass in range receive their normal share

```python
# New logic for ranged archetypes:
if grid.archetype.ranged_damage > 0 and grid.archetype.ranged_range_bins > 0:
    mass_per_track = fresh_mass / grid.num_tracks
    for t in range(grid.num_tracks):
        # Check if this track has mass in ranged bins
        has_mass = grid.cells[t, :grid.archetype.ranged_range_bins].sum() > 1e-12
        if not has_mass:
            grid.cells[t, -1] += mass_per_track
    # pool drain still uniform
else:
    # Original behavior: uniform distribution
    grid.cells[:, -1] += mass_per_track
```

#### 2b. New `ContactDamageSystem`

Applies `contact_damage * dt` to the player for each grid with mass in `center_mass`.

```python
class ContactDamageSystem(System):
    """Applies contact damage to the player from enemy mass in the center cell.
    
    For each TPGDGrid with center_mass > 0, deals
    (archetype.contact_damage * dt) damage to the player.
    Damage is NOT proportional to mass — it's a flat rate per archetype.
    """
    
    def execute(self, world: SimulationWorld, dt: float) -> None:
        player = world.get_singleton(PlayerComponent)
        if player is None or not player.is_alive:
            return
        
        for grid in world.get_components(TPGDGrid):
            if grid.archetype is None:
                continue
            if grid.center_mass < 1e-12:
                continue
            if grid.archetype.contact_damage < 1e-12:
                continue
            
            damage = grid.archetype.contact_damage * dt
            player.hp -= damage
```

#### 2c. New `RangedDamageSystem`

Applies `ranged_damage * dt` to the player from mass in outer bins.

```python
class RangedDamageSystem(System):
    """Applies ranged damage to the player from enemy mass at range.
    
    For each TPGDGrid with ranged_damage > 0, sums mass in the
    first `ranged_range_bins` ring bins and deals damage proportional
    to the mass fraction present.
    
    Damage formula:
        damage = ranged_damage * dt * (mass_in_range / max_possible_mass_in_range)
    
    Where max_possible_mass_in_range is a normalization factor
    (e.g., 1 enemy's worth of HP) to prevent tiny amounts of mass
    from dealing full damage.
    """
    
    def execute(self, world: SimulationWorld, dt: float) -> None:
        player = world.get_singleton(PlayerComponent)
        if player is None or not player.is_alive:
            return
        
        for grid in world.get_components(TPGDGrid):
            if grid.archetype is None:
                continue
            arch = grid.archetype
            if arch.ranged_damage < 1e-12 or arch.ranged_range_bins < 1:
                continue
            
            # Sum mass in the ranged bins (bins 0..ranged_range_bins-1)
            mass_in_range = grid.cells[:, :arch.ranged_range_bins].sum()
            if mass_in_range < 1e-12:
                continue
            
            # Normalize: full damage when at least one enemy's worth of mass is in range
            # Scale down proportionally for less mass
            mass_fraction = min(1.0, mass_in_range / arch.max_hp)
            damage = arch.ranged_damage * dt * mass_fraction
            
            player.hp -= damage
```

### 3. [`src/tpgd/__init__.py`](src/tpgd/__init__.py) — Export new systems

Add `ContactDamageSystem` and `RangedDamageSystem` to imports and `__all__`.

### 4. [`main.py`](src/main.py) — Add Ranger archetype + register new systems

```python
ARCHETYPES = [
    EnemyArchetype(name="zombie", max_hp=10.0, speed=2.0, contact_damage=5.0, inflow_rate=0.0),
    EnemyArchetype(name="bat", max_hp=5.0, speed=4.0, contact_damage=2.0, inflow_rate=0.0),
    EnemyArchetype(name="tank", max_hp=30.0, speed=1.0, contact_damage=15.0, inflow_rate=0.0),
    EnemyArchetype(
        name="ranger", max_hp=20.0, speed=2.0, contact_damage=5.0, inflow_rate=0.0,
        ranged_damage=8.0, ranged_range_bins=3,
    ),
]
```

Update system registration order:
```python
world.add_system(AIFleeSystem())           # 1. AI decides where to flee
world.add_system(PlayerMovementSystem())    # 2. Player moves
world.add_system(MovementRemapSystem())     # 3. Remap grids for player movement
world.add_system(InflowSystem())            # 4. Spawn new enemy mass
world.add_system(EnemyAdvanceSystem())      # 5. Enemy mass drifts inward
world.add_system(MeleeWeaponSystem())       # 6. Weapon damages nearby mass
world.add_system(ContactDamageSystem())     # 7. Contact damage from center mass
world.add_system(RangedDamageSystem())      # 8. Ranged damage from outer mass
```

Update colors/cmaps for 4 archetypes:
```python
ARCH_COLORS = ["#ff6b6b", "#ffd93d", "#6bcbff", "#69db7c"]
ARCH_CMAPS = [plt.cm.Reds, plt.cm.YlOrBr, plt.cm.Blues, plt.cm.Greens]
```

### 5. [`tests/test_tpgd.py`](tests/test_tpgd.py) — Add tests

#### ContactDamageSystem tests:
- `test_contact_damage_applied`: center_mass > 0, verify player HP decreases
- `test_no_contact_damage_when_no_mass`: center_mass = 0, verify no HP change
- `test_contact_damage_scales_with_dt`: double dt, verify double damage
- `test_contact_damage_per_archetype`: multiple grids with center_mass, verify combined damage

#### RangedDamageSystem tests:
- `test_ranged_damage_applied`: mass in ranged bins, verify player HP decreases
- `test_no_ranged_damage_when_no_mass`: no mass in range, verify no HP change
- `test_ranged_damage_scales_with_mass_fraction`: less mass = less damage
- `test_ranged_damage_zero_for_melee_archetype`: melee archetype with ranged_damage=0

#### InflowSystem suppression tests:
- `test_inflow_suppressed_when_mass_in_range`: track with mass in ranged bins doesn't receive inflow
- `test_inflow_normal_for_empty_tracks`: tracks without mass still receive inflow

---

## Execution Order

The system order matters:

```
1. AIFleeSystem         → Set player velocity
2. PlayerMovementSystem  → Apply velocity → update position
3. MovementRemapSystem   → Remap grids for new player position
4. InflowSystem          → Add new mass (with suppression for ranged tracks)
5. EnemyAdvanceSystem    → Move mass inward
6. MeleeWeaponSystem     → Player weapon damages mass
7. ContactDamageSystem   → Enemy mass in center damages player
8. RangedDamageSystem    → Enemy mass at range damages player
```

Contact/Ranged damage comes AFTER weapons, so the player can kill enemies before they deal damage in the same step.

---

## Ranger Archetype Config

```python
EnemyArchetype(
    name="ranger",
    max_hp=20.0,          # Medium durability
    speed=2.0,            # Slower advance
    contact_damage=5.0,   # Weak in melee
    inflow_rate=0.0,      # Handled by main.py random spawn
    ranged_damage=8.0,    # Lower DPS from range
    ranged_range_bins=3,  # Attacks from bins 1-3 (2m to 14m)
)
```

---

## Files to Modify

| File | Change |
|------|--------|
| `src/tpgd/archetype.py` | Add `ranged_damage`, `ranged_range_bins` fields |
| `src/tpgd/systems.py` | Modify `InflowSystem`, add `ContactDamageSystem`, `RangedDamageSystem` |
| `src/tpgd/__init__.py` | Export new systems |
| `main.py` | Add ranger archetype, register new systems, update colors |
| `tests/test_tpgd.py` | Add tests for all new functionality |
