# XP & Level-Up System Design

## Overview

Add an XP and level-up system where:
- Each enemy archetype has an `xp_value` (XP per unit of HP mass killed)
- Killing enemies closer to the player gives more XP (distance multiplier)
- Leveling up increases weapon DPS by +10% per level for both melee and ranged weapons

## Requirements

1. **XP per archetype**: Each `EnemyArchetype` has an `xp_value` field — XP awarded per unit of HP mass killed
2. **Distance multiplier**: Closer kills = more XP
   - Center cell (bin 0): 1.0× (max)
   - Ring bin 0: 0.8×
   - Ring bin 1: 0.6×
   - Ring bin 2: 0.4×
   - Ring bin 3: 0.2×
3. **Level-up**: When XP threshold is reached, level increases and DPS multiplier goes up by +0.10
4. **XP threshold**: `xp_to_next_level = level * 100` (level 1→2 needs 100 XP, level 2→3 needs 200, etc.)
5. **DPS scaling**: Both `WeaponComponent.damage_per_second` and `RangedWeaponComponent.damage_per_second` are multiplied by `LevelComponent.dps_multiplier`

## Architecture

### New/Modified Components

#### 1. `EnemyArchetype.xp_value` (new field)
```python
@dataclass(frozen=True)
class EnemyArchetype:
    # ... existing fields ...
    xp_value: float = 1.0  # XP per unit of HP mass killed
```

#### 2. `LevelComponent` (new component)
```python
@dataclass
class LevelComponent(Component):
    """Tracks player XP, level, and DPS multiplier.
    
    Attributes:
        xp: Current XP accumulated.
        level: Current player level (starts at 1).
        xp_to_next_level: XP required to reach the next level.
        dps_multiplier: Global DPS multiplier applied to all weapons.
    """
    xp: float = 0.0
    level: int = 1
    xp_to_next_level: float = 100.0  # level 1→2 needs 100 XP
    dps_multiplier: float = 1.0
```

### New/Modified Systems

#### 1. `XPSystem` (new system)
Awards XP when weapon systems deal damage to enemy mass.

**How it works:**
- Runs AFTER `MeleeWeaponSystem` and `RangedWeaponSystem`
- Compares current grid mass to a stored snapshot from the previous step
- The difference (mass removed) is mass killed by weapons
- Awards XP = `mass_killed * archetype.xp_value * distance_multiplier`
- Updates the snapshot for the next step

**Distance multiplier formula:**
```python
def _distance_multiplier(self, bin_index: int, is_center: bool) -> float:
    if is_center:
        return 1.0
    return max(0.1, 1.0 - bin_index * 0.2)
```

**Snapshot storage:**
The `XPSystem` stores a list of `(grid_id, cells_copy, center_mass_copy)` tuples internally. On each step:
1. Before weapons run: snapshot current grid state
2. After weapons run: compare, award XP, update snapshot

Wait — this requires the system to run twice or have a pre-weapon snapshot. Better approach:

**Revised approach: Weapon systems directly award XP**

Modify `MeleeWeaponSystem._apply_weapon_damage` and `RangedWeaponSystem._apply_precision_damage` to directly award XP to `LevelComponent` when they deal damage. This is simpler and more accurate.

When damage is dealt to a cell:
```python
xp_awarded = damage_dealt * grid.archetype.xp_value * distance_multiplier
level.xp += xp_awarded
```

#### 2. `LevelUpSystem` (new system)
Checks if the player has enough XP to level up and applies the DPS multiplier.

**Logic:**
```python
def execute(self, world, dt):
    level = world.get_singleton(LevelComponent)
    if level is None:
        return
    
    while level.xp >= level.xp_to_next_level:
        level.xp -= level.xp_to_next_level
        level.level += 1
        level.xp_to_next_level = level.level * 100  # Next threshold
        level.dps_multiplier = 1.0 + (level.level - 1) * 0.10  # +10% per level
```

### Modified Systems

#### 1. `MeleeWeaponSystem._apply_weapon_damage`
After dealing damage to a cell, award XP:
```python
# After subtracting damage from a cell:
if grid.archetype and grid.archetype.xp_value > 0:
    xp = dmg * grid.archetype.xp_value * distance_multiplier
    level.xp += xp
```

#### 2. `RangedWeaponSystem._apply_precision_damage`
Same pattern — after dealing damage, award XP.

## Execution Order

```
1. AIFleeSystem           — AI decides where to flee
2. PlayerMovementSystem    — Player moves
3. MovementRemapSystem     — Remap grids for player movement
4. InflowSystem            — Spawn new enemy mass
5. EnemyAdvanceSystem      — Enemy mass drifts inward
6. SpawnerSystem           — Spawner maintains range + spawns
7. MeleeWeaponSystem       — Melee AoE weapon damages nearby mass
8. RangedWeaponSystem      — Ranged precision weapon hits closest cell
9. XPSystem                — Award XP for damage dealt (NEW)
10. LevelUpSystem          — Check for level-up and apply DPS multiplier (NEW)
11. ContactDamageSystem    — Contact damage from center mass
12. RangedDamageSystem     — Ranged damage from outer mass
```

## Test Plan

### TestXPSystem (new test class)

| # | Test | Description |
|---|------|-------------|
| 1 | `test_xp_awarded_for_melee_kill` | Melee weapon kills center mass, verify XP awarded |
| 2 | `test_xp_awarded_for_ranged_kill` | Ranged weapon kills ring mass, verify XP awarded |
| 3 | `test_distance_multiplier_center` | Center kill gives max XP (1.0×) |
| 4 | `test_distance_multiplier_outer` | Outer bin kill gives less XP (0.2×) |
| 5 | `test_no_xp_when_no_damage` | No damage = no XP |
| 6 | `test_xp_scales_with_archetype_value` | Higher xp_value = more XP |
| 7 | `test_no_level_component_no_crash` | Missing LevelComponent doesn't crash |

### TestLevelUpSystem (new test class)

| # | Test | Description |
|---|------|-------------|
| 8 | `test_level_up_increases_multiplier` | Level up increases dps_multiplier by 0.10 |
| 9 | `test_level_up_resets_xp_threshold` | XP threshold increases after level up |
| 10 | `test_multiple_level_ups` | Multiple level ups stack correctly |
| 11 | `test_no_level_up_below_threshold` | XP below threshold = no level up |
| 12 | `test_excess_xp_carries_over` | Excess XP carries over after level up |
| 13 | `test_no_level_component_no_crash` | Missing LevelComponent doesn't crash |

### Modified Tests

| # | Test | Description |
|---|------|-------------|
| 14 | Update `test_damages_center_mass` | Add LevelComponent to world, verify XP is also awarded |
| 15 | Update `test_hits_center_mass` | Add LevelComponent to world, verify XP is also awarded |

## Files to Modify

| File | Changes |
|------|---------|
| `src/tpgd/archetype.py` | Add `xp_value: float = 1.0` field |
| `src/tpgd/components.py` | Add `LevelComponent` dataclass |
| `src/tpgd/systems.py` | Add `XPSystem` and `LevelUpSystem` classes; modify `MeleeWeaponSystem._apply_weapon_damage` and `RangedWeaponSystem._apply_precision_damage` to award XP |
| `src/tpgd/__init__.py` | Export `LevelComponent`, `XPSystem`, `LevelUpSystem` |
| `tests/test_tpgd.py` | Add `TestXPSystem` and `TestLevelUpSystem` test classes; update existing weapon tests |
| `main.py` | Add `LevelComponent` to world; add `XPSystem` and `LevelUpSystem` to execution order |

## Mermaid Diagram

```mermaid
flowchart LR
    subgraph Components
        EC[EnemyArchetype<br/>+xp_value]
        LC[LevelComponent<br/>xp, level,<br/>dps_multiplier]
        WC[WeaponComponent<br/>damage_per_second]
        RC[RangedWeaponComponent<br/>damage_per_second]
    end

    subgraph Systems
        MWS[MeleeWeaponSystem]
        RWS[RangedWeaponSystem]
        XPS[XPSystem<br/>Awards XP]
        LUS[LevelUpSystem<br/>Checks threshold]
    end

    MWS -->|deals damage| WC
    RWS -->|deals damage| RC
    MWS -->|awards XP| XPS
    RWS -->|awards XP| XPS
    XPS -->|adds XP| LC
    LUS -->|reads| LC
    LUS -->|scales DPS| WC
    LUS -->|scales DPS| RC
    EC -->|xp_value| XPS
```

## Implementation Notes

1. **XP awarded at damage time, not kill time**: Since the TPGD grid uses continuous HP mass (not discrete enemies), XP is awarded proportionally as damage is dealt. This means you get partial XP for partially damaging an enemy.

2. **Distance multiplier uses bin_index**: The weapon systems already know which bin they're damaging. The distance multiplier is applied at the cell level.

3. **LevelComponent is a singleton**: Like PlayerComponent, there should be exactly one LevelComponent in the world.

4. **DPS multiplier is read by weapon systems**: The weapon systems read `LevelComponent.dps_multiplier` and multiply their `damage_per_second` by it. This means we don't need to modify the weapon component values directly.

5. **Level-up happens immediately**: When XP threshold is reached, level-up happens on the next system execution. Multiple level-ups can happen in one step if enough XP was earned.
