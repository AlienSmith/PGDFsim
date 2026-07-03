# TPGD Simulation Architecture

**Language**: Python (for SLM/vLLM integration)

## Design Philosophy

Pythonic and pragmatic — not a Rust ECS clone. Use Python's strengths:

- **`@dataclass`** for components (simple data containers)
- **Plain lists** for storage (Python's object model handles this fine)
- **Simple classes with `execute()`** for systems (no abstract base class ceremony needed)
- **NumPy** for the polar grid math (the real performance win)
- **World** as a simple orchestrator that holds components and runs systems in order

## Module Structure

```
src/
  simulation/
    __init__.py       - Public API exports
    world.py          - SimulationWorld — orchestrator
    component.py      - Component marker (just a base class for type checking)
    system.py         - System base class (optional, could just be any object with execute())
    types.py          - Shared types (Vector2)

  tpgd/
    __init__.py
    components.py     - TPGDGrid, PlayerComponent
    archetype.py      - EnemyArchetype
    systems.py        - All TPGD systems in one module (simple enough)
```

## Core Framework — Pythonic and Minimal

### Component

```python
@dataclass
class Component:
    """Base class for all components. Just for type identification."""
    pass
```

### System

```python
class System:
    """Base class for all systems. execute() is the only contract."""
    def execute(self, world: 'SimulationWorld', dt: float) -> None:
        raise NotImplementedError
```

### SimulationWorld

```python
@dataclass
class SimulationWorld:
    """
    The orchestrator. Holds components in typed lists and runs systems in order.
    
    Components are stored in a dict keyed by type:
      {TPGDGrid: [grid1, grid2, ...], PlayerComponent: [player]}
    
    Systems are stored in an ordered list:
      [InflowSystem(), MovementRemapSystem(), ...]
    """
    components: dict[type, list] = field(default_factory=lambda: defaultdict(list))
    systems: list = field(default_factory=list)
    time: float = 0.0

    def add_component(self, component):
        self.components[type(component)].append(component)

    def get_components(self, component_type):
        return self.components.get(component_type, [])

    def add_system(self, system):
        self.systems.append(system)

    def step(self, dt: float):
        for system in self.systems:
            system.execute(self, dt)
        self.time += dt
```

## TPGD Components

### TPGDGrid

```python
@dataclass
class TPGDGrid(Component):
    """
    One per enemy archetype. Stores enemy HP mass as a polar density grid.
    """
    # Configuration
    num_tracks: int = 12
    num_bins: int = 5
    bin_width: float = 4.0
    
    # State
    cells: np.ndarray = field(default_factory=lambda: np.zeros((12, 5)))
    inflow_pool: float = 0.0
    
    # Archetype
    archetype: 'EnemyArchetype' = None
    
    @property
    def max_range(self) -> float:
        return self.num_bins * self.bin_width
```

### PlayerComponent

```python
@dataclass
class PlayerComponent(Component):
    position: Vector2 = field(default_factory=lambda: Vector2(0.0, 0.0))
    velocity: Vector2 = field(default_factory=lambda: Vector2(0.0, 0.0))
    hp: float = 100.0
    max_hp: float = 100.0
```

### EnemyArchetype

```python
@dataclass
class EnemyArchetype:
    """Not a component — just shared archetype data."""
    name: str
    max_hp: float
    speed: float
    contact_damage: float
    inflow_rate: float
```

## TPGD Systems

### InflowSystem

```python
class InflowSystem(System):
    """
    Pours new enemy mass into the outermost radial bin.
    Mass = inflow_rate * dt, distributed uniformly across all tracks.
    """
    def execute(self, world, dt):
        for grid in world.get_components(TPGDGrid):
            mass = grid.archetype.inflow_rate * dt
            mass_per_track = mass / grid.num_tracks
            grid.cells[:, -1] += mass_per_track
```

### MovementRemapSystem

```python
class MovementRemapSystem(System):
    """
    Remaps all grids when the player moves.
    The grid is player-centered, so player movement shifts every cell.
    Mass pushed beyond max_range is recycled into inflow_pool.
    
    Algorithm: TBD (fractional polar interpolation or quantized shift)
    """
    def execute(self, world, dt):
        player_delta = world.player.velocity * dt
        for grid in world.get_components(TPGDGrid):
            self._remap_grid(grid, player_delta)
    
    def _remap_grid(self, grid, delta):
        # TODO: Implement remapping algorithm
        pass
```

### EnemyAdvanceSystem

```python
class EnemyAdvanceSystem(System):
    """
    Enemy mass drifts inward toward the player at the archetype's speed.
    """
    def execute(self, world, dt):
        for grid in world.get_components(TPGDGrid):
            self._advance(grid, dt)
    
    def _advance(self, grid, dt):
        # TODO: Implement inward drift
        pass
```

## Usage

```python
# Create world
world = SimulationWorld()

# Add player
player = PlayerComponent(position=Vector2(0, 0))
world.add_component(player)

# Add enemy grids
zombie_arch = EnemyArchetype(name="zombie", speed=2.0, contact_damage=5.0, inflow_rate=10.0)
zombie_grid = TPGDGrid(archetype=zombie_arch)
world.add_component(zombie_grid)

# Register systems
world.add_system(InflowSystem())
world.add_system(MovementRemapSystem())
world.add_system(EnemyAdvanceSystem())

# Run
for _ in range(1800):
    world.step(1/60)
```

## Implementation Order

1. **Framework core** — `Component`, `System`, `SimulationWorld`, `Vector2`
2. **TPGD components** — `TPGDGrid`, `PlayerComponent`, `EnemyArchetype`
3. **TPGD systems** — `InflowSystem`, `MovementRemapSystem`, `EnemyAdvanceSystem`
4. **Unit tests** for each system
5. **Integration test** — spawn entities, run steps, verify state

## Open Questions (Deferred)

- Player movement remapping algorithm
- Inflow distribution strategy
- Enemy movement behavior details
