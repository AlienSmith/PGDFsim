# 🚀 Project Spec: The TPGD AI Director Pipeline

## Core Philosophy

A single-player, ultra-low-budget action roguelike in the style of *Vampire Survivors*, where a Small Language Model (SLM) acts as a dynamic backend game director.

The SLM monitors a highly compressed game state and pulls macro configuration levers to shape:

- Narrative pacing
- Player difficulty curve
- Enemy pressure and wave composition
- Level-up choice framing

Its inference latency is hidden entirely inside the level-up pause menu.

---

## 🧭 Component 1: The Bounded TPGD Simulation Engine

Instead of tracking thousands of individual entity vectors, the game state is translated into a **Two-Tier Polar Grid Density (TPGD)** fluid model made of separate density grids per enemy type.

### Spatial Layout

The simulation uses a localized **simulation bubble** centered on the player:

- **12 angular tracks**
  - 30° slices, similar to a clock face
- **5 radial bins**
  - Example: 4 meters per bin
  - Maximum simulated weapon range: 20 meters

### Per-Enemy-Type State Grids

The core state is not one global matrix. Instead, the simulation maintains one TPGD grid per enemy type or enemy archetype:

```text
EnemyTypeGrid = 12 angular tracks × 5 radial bins
```

Each cell stores floating-point **Total HP Mass** for that specific enemy type instead of individual enemy instances.

This keeps the model compact while preserving important differences between enemy archetypes, such as:

- Max HP
- Movement speed
- Contact damage
- Attack range
- Elite or special-unit behavior
- Damage resistance or vulnerability profiles

### Boundary Inflow Pool

The world outside the 20-meter simulation bubble is ignored.

Enemies outside the bubble are represented as an abstract numerical stream:

```text
λ units / second
```

This stream pours enemy mass into the outermost radial bin.

### Player-Movement Remapping and Boundary Recycling

Player movement must remap every per-enemy-type grid because the simulation bubble is player-centered. The exact flow model between polar-grid cells is still an open technical question.

The unresolved design question:

```text
When the player moves by Δx during a time step, how should enemy HP mass flow between neighboring radial bins and angular tracks?
```

Candidate approaches to investigate later:

- Quantized bin shifts when movement crosses radial or angular thresholds.
- Fractional mass transfer between neighboring bins based on player displacement.
- A hybrid model with integer shifts for large motion and fractional spillover for smooth motion.
- A fluid-style advection model adapted to polar-grid density cells.

The boundary rule is simpler and can be decided independently: mass pushed beyond the outer radial bin is not destroyed permanently. Instead, it is recycled into the abstract future inflow pool for the same enemy type.

This keeps kiting from becoming free enemy deletion while leaving the exact polar-grid flow model available for later research.

### Consistency: Overkill Fix

Because each enemy type has its own grid, single-target weapon damage can use that archetype's **Max HP** when estimating overkill waste.

This prevents a fluid HP pool from unnaturally absorbing damage that should have been lost after killing an enemy. Mixed enemy-type cells are avoided because each archetype is represented in its own grid.

---

## 💎 Component 2: Abstracted Game Systems

### XP Collection Efficiency Coefficient

To avoid pathfinding toward individual gems, XP collection is modeled as a flat efficiency shortcut:

```text
XP = Killed_HP × η
```

Where:

- `η` is the XP collection efficiency coefficient.
- Higher `η` means the player captures more value from defeated enemies.

### Passive Item Layer

Utility upgrades directly improve the `η` multiplier.

Examples:

- Magnet Range
- Movement Speed
- Other collection or mobility passives

A possible range:

```text
Base η: 0.70
Max η:  0.95
```

This mimics a thorough screen sweep without calculating each individual pickup asset.

### Arbitrary Time Steps

The math loop operates analytically and supports multiple simulation rates:

| Use Case | Time Step | Purpose |
|---|---:|---|
| Player-facing gameplay | `dt = 0.016s` | Smooth 60 FPS gameplay |
| Training / background data generation | `dt = 1.0s` | Fast analytical simulation |

A full 20-minute run can be simulated in under 50 milliseconds for training or background data-generation loops.

### Time-Step Simulation Loop

The simulation advances through explicit time-step iterations. At each step, the engine updates the player, remaps all enemy-type grids, resolves weapons, advances enemy behavior, and applies bookkeeping.

A baseline update order:

1. **Update player state**
   - Apply movement input.
   - Resolve player velocity and position delta.

2. **Remap enemy grids due to player movement**
   - The TPGD bubble is player-centered, so player movement shifts every enemy-type grid in relative coordinates.
   - The exact polar-grid flow model is still unresolved and should be researched separately.
   - Mass pushed outside the outer radial bin is recycled into that enemy type's future boundary inflow.

3. **Update weapons**
   - Each weapon iterates through the enemy-type grids it can affect.
   - Damage is applied according to weapon rules such as single-target, area, piercing, radial, cone, or orbiting behavior.
   - Killed HP mass is accumulated for XP and drop simulation.

4. **Update enemies**
   - Each enemy-type grid applies its own movement behavior, pressure toward the player, contact damage, and special effects.
   - Enemy mass can shift between radial bins and angular tracks according to archetype-specific movement rules.

5. **Resolve player damage and survival checks**
   - Enemy mass within dangerous inner bins contributes to contact or attack pressure.
   - The engine applies damage to the player according to enemy-type traits and guardrails.

6. **Update rewards and director observations**
   - Convert killed HP mass into XP using the collection efficiency model.
   - Generate compact observation summaries for the SLM director.
   - Track pacing, threat geometry, and combat equilibrium.

---

## ⏱️ Component 3: UX Windows & The SLM Pipeline

The SLM pipeline is designed around natural pauses in gameplay, especially the level-up menu.

```text
[ Intense 60 FPS Combat ] ➔ [ Player Levels Up ] ➔ [ Action Freezes Completely ]
                                                           │
  [ Player Evaluates & Picks Items ] ◄──(Hides Latency)────┼──► [ Local SLM Fires ]
  [ 2 to 5 Second Natural Pause    ]                       │    [ Generates Level-Up Choice ]
                                                           ▼    [ Compiles Next Wave JSON   ]
[ Action Resumes Seamlessly ] ◄────────────────────────────┘
```

### Ability 1: The Observer

The simulation compresses the set of per-enemy-type `12 × 5` grids into a tiny text block tracking:

- **Threat Geometry**
  - Examples: Pincer, Surrounded
- **Imminence**
  - Seconds until breach
- **Combat Equilibrium**
  - DPS surplus or deficit

### Ability 2: The Plot Director

The local SLM uses a Chain-of-Thought (CoT) reasoning block to outline a mechanical counter-strategy matching the player's structural flaws.

Target runtime profile:

- Local edge-device execution
- Approximately 2B–4B parameters
- No cloud dependency required

### Ability 3: The Config Compiler

The SLM translates its intent into a strict JSON config file that can:

- Modify enemy traits
- Inject health drops
- Spawn custom wave tracking
- Create special level-up choice templates

---

## 📈 Component 4: Baseline Balance & Player Autonomy

### The Single-Player Rule

Becoming totally overpowered is the goal.

The baseline engine guarantees a predictable difficulty ladder, but leaves the power ceiling completely uncapped so players can discover broken item synergies.

### The Sandbox Boundaries

The SLM does not dictate raw values directly.

Instead, it outputs multipliers that are clamped tightly between hard engine guardrails.

Example guardrail:

```text
Max spawn modifier: 2.0x
```

These guardrails protect:

- Runtime performance
- Player fairness
- Difficulty readability
- The game from instantly fatal AI-generated spikes

---

## Open Design Questions to Track

The following unresolved issues should be addressed one by one before the simulation design becomes implementation-ready.

- [ ] **Grid remapping flow model**
  - Still unresolved: define how player movement transfers HP mass between neighboring radial bins and angular tracks.
  - Candidate approaches include quantized bin shifts, fractional transfer, hybrid shift-plus-spillover, or polar-grid advection.
  - The chosen model should explain conservation, smoothing, numerical stability, and behavior at angular boundaries.
  - Boundary recycling is already decided separately: mass pushed beyond the outer radial bin returns through future inflow.

- [ ] **Weapon targeting and grid iteration rules**
  - Deferred for now because weapon behavior should be designed per weapon rather than as one global targeting model.
  - Each weapon will eventually define its own rules for choosing enemy-type grids and cells.
  - Each weapon will also define its own representation for radial, cone, orbiting, piercing, chain, area, or special behavior against density grids.
  - Weapon cooldown behavior during larger analytical time steps remains unresolved.

- [ ] **Damage distribution inside a cell**
  - Define how single-target damage is applied to abstract HP mass.
  - Define how overkill waste is estimated within one enemy-type grid.
  - Decide how critical hits, damage-over-time, knockback, freezing, burning, and debuffs are represented.
  - Decide whether cells need extra fields beyond HP mass.

- [ ] **Enemy attack pressure formulas**
  - Define how nearby HP mass converts into enemy count, contact pressure, or attack pressure.
  - Decide whether damage scales linearly with mass or saturates after a crowding threshold.
  - Specify how attack cadence, range, contact damage, and special attacks work per enemy type.
  - Add safeguards against unavoidable damage spikes.

- [x] **Boundary and kiting anti-exploit rules**
  - Pushed-out mass is recycled into future inflow instead of being permanently deleted.
  - Recycled mass preserves enemy type because each archetype has its own grid and inflow pool.
  - This avoids free threat deletion while keeping the boundary model simple.
  - Directional pressure memory is intentionally deferred unless playtesting shows kiting is still exploitable.

- [ ] **XP and pickup economy approximation**
  - Decide which stats affect `η`: magnet range, movement speed, pickup delay, routing quality, or pickup conversion perks.
  - Decide whether movement speed affects XP directly, indirectly, or not at all.
  - Decide whether XP gems persist as abstract off-screen value instead of being harvested instantly.
  - Define missed XP, delayed XP, and screen-clearing pickup behavior.

- [ ] **SLM output contract and guardrails**
  - Define the exact JSON schema the SLM can output.
  - Decide which values are directly controllable and which must come from predefined templates.
  - Set min/max clamps for spawn rate, enemy HP, enemy speed, drops, and special waves.
  - Define fallback behavior for invalid, late, or unsafe SLM outputs.

---

## Summary

The TPGD AI Director Pipeline combines:

1. A lightweight per-enemy-type polar-grid simulation model
2. Abstracted XP and passive item systems
3. SLM-driven pacing during natural UX pauses
4. Strict balance guardrails that preserve player agency

The result is a low-cost, single-player roguelike architecture where AI dynamically shapes macro-level pressure without needing expensive real-time entity simulation or cloud inference.
