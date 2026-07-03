# Archetype Feasibility Analysis

## Context: Our Mass-Density Model

Our TPGD framework uses a **continuous mass-density** model — we don't track individual enemies. Each archetype has a [`TPGDGrid`](../src/tpgd/components.py:12) storing HP mass distributed across 12 angular tracks × 4 radial bins. Mass flows inward via [`EnemyAdvanceSystem`](../src/tpgd/systems.py:206), remaps on player movement via [`MovementRemapSystem`](../src/tpgd/systems.py:37), and is damaged proportionally via [`MeleeWeaponSystem`](../src/tpgd/systems.py:312).

This is fundamentally different from entity-based simulation. Some archetypes map naturally, others require new concepts.

---

## 1. Pinky Demon (The Hard Rusher) — EASY

**Behavior:** High-speed charger that sprints straight at the player.

**Current framework support:**
- `EnemyArchetype.speed` already exists — set to 8–10 m/s (vs. zombie's 2 m/s)
- [`EnemyAdvanceSystem`](../src/tpgd/systems.py:223) already handles fractional bin advancement — a fast charger advances multiple bins per step
- The "overshoot" behavior (enemy passes through center and emerges behind player when they sidestep) is **already handled** by [`MovementRemapSystem`](../src/tpgd/systems.py:68) — when the player moves laterally, center mass that was at `(0,0)` gets remapped to the opposite side

**What's needed:**
- Just a new archetype definition with high speed
- Optionally: a `contact_damage_multiplier` field on `EnemyArchetype` if chargers should deal more contact damage

**Example config:**
```python
EnemyArchetype(name="pinky", max_hp=15.0, speed=8.0, contact_damage=10.0, inflow_rate=3.0)
```

---

## 2. Imp / Cacodemon (The Projectile Spammer) — MODERATE

**Behavior:** Fires slow, predictable projectiles creating a "bullet curtain" the player must weave through.

**Challenge:** Projectiles are discrete entities with positions and velocities, not continuous mass. Our grid stores enemy HP, not projectile positions.

**Approach: Projectile Density Grid**

Add a new component and system:

```mermaid
flowchart LR
    A[ProjectileGrid] --> B[ProjectileSpawnSystem]
    B --> C[ProjectileAdvanceSystem]
    C --> D[ProjectileHitSystem]
    D --> A
    
    E[EnemyGrid] -- spawns projectiles --> B
    C -- projectiles move radially inward --> C
    D -- projectiles reach center --> F[Damage player]
```

**New component:** [`ProjectileGrid`](../src/tpgd/components.py) — similar to `TPGDGrid` but stores projectile damage mass instead of HP mass. Same 12×4 layout.

**New systems:**
1. `ProjectileSpawnSystem` — For each cell in an Imp's `TPGDGrid` that has mass, spawn a fraction of that mass as projectile damage in the corresponding `ProjectileGrid` cell. Projectiles move slower than the enemy advance (e.g., 3 m/s).
2. `ProjectileAdvanceSystem` — Moves projectile mass inward radially (same math as `EnemyAdvanceSystem` but at projectile speed).
3. `ProjectileHitSystem` — When projectile mass reaches the center cell, deal damage to the player proportional to the projectile mass.

**Why this works:**
- The "bullet curtain" emerges naturally: multiple Imp cells firing creates overlapping projectile tracks
- Player weaving = moving laterally, which remaps both enemy grids AND projectile grids via the existing `MovementRemapSystem`
- No entity tracking needed — it's all continuous density

**Estimated effort:** ~80 lines of new code (1 component + 3 systems)

---

## 3. Shotgun Guy (The Hitscanner) — MODERATE

**Behavior:** Stops, aims a red laser at the player for 1.5s, then fires an instant-hit blast. Player must break line-of-sight or dodge.

**Approach: Telegraphed Zone + State Machine**

```mermaid
stateDiagram-v2
    [*] --> Idle
    Idle --> Telegraphing: mass in cell, player in same track
    Telegraphing --> Firing: 1.5s elapsed
    Firing --> Cooldown: blast resolved
    Cooldown --> Idle: 2s elapsed
    Telegraphing --> Idle: player moves out of track
```

**New component:** `ShotgunZone` — per-archetype component tracking:
- `telegraph_timer: float` — counts down from 1.5s
- `cooldown_timer: float` — counts down from 2s
- `state: str` — "idle", "telegraphing", "firing", "cooldown"
- `target_track: int` — which angular track the laser is aimed at
- `target_bin: int` — which radial bin the shotgunner is in
- `damage: float` — blast damage

**New system:** `ShotgunSystem`
1. Find the cell with the most Shotgun Guy mass
2. If `state == "idle"` and mass > threshold → transition to "telegraphing", record `target_track` and `target_bin`
3. If `state == "telegraphing"`:
   - Check if player has moved out of `target_track` (using player velocity direction) → if so, return to "idle" (dodged!)
   - Decrement timer. If timer hits 0 → transition to "firing"
4. If `state == "firing"`:
   - Deal damage to player proportional to mass in `target_bin` along `target_track`
   - Transition to "cooldown"
5. If `state == "cooldown"` → decrement timer, return to "idle"

**Why this works:**
- The grid already tells us where Shotgun Guy mass is concentrated
- "Breaking line of sight" = player moving out of that angular track
- The 1.5s telegraph creates the dodge-or-die gameplay

**Estimated effort:** ~100 lines (1 component + 1 system)

---

## 4. Pain Elemental (The Spawner) — EASY

**Behavior:** Stays at distance, spawns fast small threats (Lost Souls). Must be killed first or screen fills with chaff.

**Approach: Cross-Grid Inflow**

This maps beautifully to our existing architecture:

```mermaid
flowchart LR
    A[PainElemental Grid] -- has mass at bin 3-4 --> B[SpawnerSystem]
    B -- spawns Lost Soul mass --> C[LostSoul Grid]
    C -- high speed advance --> D[Center]
    A -- normal advance --> D
```

**What's needed:**
- A new `SpawnerComponent` that links a spawner archetype to its spawned archetype:
  ```python
  @dataclass
  class SpawnerComponent(Component):
      spawner_archetype_name: str
      spawned_archetype_name: str
      spawn_rate: float  # fraction of spawner mass converted per second
      spawn_range_bin: int  # which radial bin to spawn into (e.g., 3 = far)
  ```
- A new `SpawnerSystem` that:
  1. For each `SpawnerComponent`, finds the spawner's `TPGDGrid` and the spawned's `TPGDGrid`
  2. Converts `spawn_rate * dt` fraction of the spawner's mass into spawned mass at `spawn_range_bin`
  3. The spawned archetype (Lost Soul) has high speed (6-8 m/s) so it rushes the player fast

**Why this works:**
- The "fill the screen" effect = Lost Soul mass accumulates faster than the player can kill it
- "Priority target" = the Spawner's mass is what generates the Lost Souls, so killing it (reducing its mass to 0) stops the spawns
- The existing weapon system already distributes damage proportionally — if the player's weapon hits both Pain Elemental and Lost Soul grids, they can choose to focus fire by... well, in our model the weapon hits everything in range proportionally. To make the Spawner a true priority target, we'd need a **targeting system** (see below).

**Optional enhancement — Targeting System:**
Add a `target_archetype` field to `WeaponComponent`:
```python
@dataclass
class WeaponComponent(Component):
    name: str = "melee"
    range: float = 4.0
    damage_per_second: float = 50.0
    target_archetype: str | None = None  # None = hit all
```
When `target_archetype` is set, the weapon only damages that archetype's grid. The AI flee system could then be extended to prioritize approaching the Spawner's mass.

**Estimated effort:** ~50 lines (1 component + 1 system)

---

## 5. Arch-vile (The Support) — HARD

**Behavior:** Revives dead enemies or buffs nearby ones. Must be hunted down through the horde.

**Challenge 1 — Reviving:** Our mass-density model doesn't track individual deaths. When mass is removed by weapons, it's just gone. To "revive," we'd need to either:
- Track removed mass in a "graveyard" pool per archetype (possible but adds complexity)
- Have the Arch-vile generate new mass from nothing (simpler, but doesn't feel like "reviving")

**Challenge 2 — Buffing:** This is more feasible. The Arch-vile's presence could apply a multiplier to nearby cells.

**Approach: Aura Buff System**

```mermaid
flowchart LR
    A[Archvile Grid] -- mass present in cell --> B[BuffAuraSystem]
    B -- applies multiplier --> C[All enemy grids in adjacent cells]
    C -- buffed speed/damage --> D[EnemyAdvanceSystem]
```

**New component:** `BuffAuraComponent`:
```python
@dataclass
class BuffAuraComponent(Component):
    source_archetype: str  # "archvile"
    radius_bins: int = 1   # affects adjacent ring bins
    speed_multiplier: float = 1.5
    damage_multiplier: float = 2.0
```

**New system:** `BuffAuraSystem`
1. For each `BuffAuraComponent`, find the source grid
2. For each cell in the source grid that has mass, mark adjacent cells (same track, ±1 bin) as "buffed"
3. Apply multipliers to `EnemyAdvanceSystem` and contact damage calculations for buffed cells

**Challenge 3 — "Must hunt it down":** The AI flee system currently flees from all mass. To make the player approach the Arch-vile, we'd need:
- A `target_override` on `AIFleeSystem` that, when an Arch-vile is present, reverses the flee direction toward the Arch-vile's mass instead of away
- Or a separate `HuntSystem` that overrides player velocity when a high-priority target exists

**Estimated effort:** ~120 lines (1 component + 2 systems + AI override)

---

## Summary

| Archetype | Difficulty | Key New Code | Lines |
|-----------|-----------|-------------|-------|
| Pinky (Rusher) | **Easy** | Archetype config only | ~5 |
| Imp (Projectile) | **Moderate** | `ProjectileGrid` + 3 systems | ~80 |
| Shotgun Guy (Hitscanner) | **Moderate** | `ShotgunZone` + state machine | ~100 |
| Pain Elemental (Spawner) | **Easy** | `SpawnerComponent` + 1 system | ~50 |
| Arch-vile (Support) | **Hard** | `BuffAura` + revive tracking + AI override | ~120 |

**Total estimated new code:** ~350 lines across all 5 archetypes.

**None of these require changing the core framework** ([`SimulationWorld`](../src/simulation/world.py), [`Component`](../src/simulation/component.py), [`System`](../src/simulation/system.py)). All can be implemented as new components and systems within the existing TPGD module.
