# Spawner Archetype Implementation Plan

## Overview

The Spawner is a support enemy that doesn't attack directly but continuously spawns mass into another archetype's grid (zombies). It actively maintains a medium range from the player — not charging in like melee enemies, not stopping like the Ranger, but dynamically correcting its position to stay at `hold_bin`.

**Player incentive:** Chase the spawner to stop the zombie inflow.

---

## Changes

### 1. New Component: [`src/tpgd/components.py`](src/tpgd/components.py) — `SpawnerComponent`

```python
@dataclass
class SpawnerComponent(Component):
    """Marks a TPGDGrid as a spawner that produces minions.

    The spawner maintains position at hold_bin and periodically
    transfers mass to a target archetype's grid.

    Attributes:
        target_grid: The TPGDGrid that receives spawned mass.
        spawn_rate: HP mass spawned per second.
        hold_bin: Radial bin index to maintain position at.
    """
    target_grid: TPGDGrid | None = None
    spawn_rate: float = 5.0
    hold_bin: int = 2
```

### 2. New System: [`src/tpgd/systems.py`](src/tpgd/systems.py) — `SpawnerSystem`

```python
class SpawnerSystem(System):
    """Handles spawner behavior: range maintenance + spawning.

    Runs AFTER EnemyAdvanceSystem:
    1. For each track, correct mass position to hold_bin
       - Mass in bins < hold_bin → push outward to hold_bin
       - Mass in bins > hold_bin → pull inward to hold_bin
    2. Transfer spawn_rate * dt mass to target grid's outermost bin
       distributed uniformly across all tracks
    """

    def execute(self, world: SimulationWorld, dt: float) -> None:
        for spawner in world.get_components(SpawnerComponent):
            grid = self._find_grid(world, spawner)
            if grid is None or spawner.target_grid is None:
                continue

            self._maintain_range(grid, spawner)
            self._spawn(grid, spawner, dt)

    def _maintain_range(self, grid: TPGDGrid, spawner: SpawnerComponent) -> None:
        """Pull mass back to hold_bin if it drifted too far or too close."""
        hold = spawner.hold_bin
        for t in range(grid.num_tracks):
            # Mass that advanced past hold_bin → push back to hold_bin
            for b in range(hold):
                if grid.cells[t, b] > 1e-12:
                    grid.cells[t, hold] += grid.cells[t, b]
                    grid.cells[t, b] = 0.0

            # Mass that drifted outward past hold_bin → pull back to hold_bin
            for b in range(hold + 1, grid.num_ring_bins):
                if grid.cells[t, b] > 1e-12:
                    grid.cells[t, hold] += grid.cells[t, b]
                    grid.cells[t, b] = 0.0

    def _spawn(self, grid: TPGDGrid, spawner: SpawnerComponent, dt: float) -> None:
        """Transfer mass to target grid."""
        total_spawn = spawner.spawn_rate * dt
        if total_spawn < 1e-12:
            return

        # Distribute spawned mass uniformly across target grid's outermost bin
        mass_per_track = total_spawn / spawner.target_grid.num_tracks
        spawner.target_grid.cells[:, -1] += mass_per_track
```

### 3. Execution Order

```
1. AIFleeSystem
2. PlayerMovementSystem
3. MovementRemapSystem
4. InflowSystem
5. EnemyAdvanceSystem
6. SpawnerSystem        ← NEW: correct range + spawn
7. MeleeWeaponSystem
8. ContactDamageSystem
9. RangedDamageSystem
```

### 4. Archetype Config

```python
EnemyArchetype(
    name="spawner",
    max_hp=20.0,        # Same as Ranger — medium durability
    speed=2.5,          # Slightly faster than Ranger (maintains distance)
    contact_damage=0.0, # No direct attack
    inflow_rate=0.0,
)
```

### 5. main.py Changes

- Add spawner archetype to `ARCHETYPES`
- Import `SpawnerComponent`, `SpawnerSystem`
- Register `SpawnerSystem` in execution order
- Set up `SpawnerComponent` referencing the zombie grid
- Add 5th color/cmap (purple)

### 6. Tests

**SpawnerSystem tests:**
- `test_maintains_range`: Mass in bin 0 gets pushed to hold_bin
- `test_pulls_back_outward_mass`: Mass in bin 3 gets pulled to hold_bin
- `test_spawns_mass_to_target`: Mass appears in target grid after spawn
- `test_spawn_scales_with_dt`: Double dt = double spawn
- `test_no_spawn_when_no_target`: No target grid → no spawn
- `test_spawner_does_not_attack`: contact_damage=0 → no contact damage

---

## Files to Modify

| File | Change |
|------|--------|
| `src/tpgd/components.py` | Add `SpawnerComponent` |
| `src/tpgd/systems.py` | Add `SpawnerSystem` |
| `src/tpgd/__init__.py` | Export new component and system |
| `main.py` | Add spawner archetype, register system, 5th color |
| `tests/test_tpgd.py` | Add tests for SpawnerSystem |
