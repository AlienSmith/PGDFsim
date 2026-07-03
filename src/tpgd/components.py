from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from src.simulation import Component, Vector2
from .archetype import EnemyArchetype


@dataclass
class TPGDGrid(Component):
    """A polar density grid for one enemy archetype.

    Stores enemy HP mass as a 2D array of [angular_track][radial_bin].
    The grid is player-centered — player movement remaps all cells.

    Layout:
        - 12 angular tracks: 30° slices, track 0 = positive x-axis, counter-clockwise
        - 4 radial ring bins (bins 1-4): concentric rings from player outward
        - 1 center cell (bin 0): a single cell with no angular division
          Mass that reaches the center loses angular information and pools
          in center_mass. When mass emerges from the center, it distributes
          uniformly across all tracks.

    The cells array has shape (num_tracks, num_ring_bins) where num_ring_bins = num_bins - 1.
    Bin indices in the cells array correspond to radial bins 1 through num_bins-1.
    The center (bin 0) is stored separately in center_mass.

    Attributes:
        num_tracks: Number of angular divisions (default 12).
        num_bins: Total number of radial divisions including center (default 5).
        num_ring_bins: Number of ring bins (num_bins - 1, default 4).
        bin_width: Width of each radial bin in meters (default 4.0).
        cells: 2D NumPy array of shape (num_tracks, num_ring_bins) storing HP mass.
        center_mass: HP mass in the center cell (no angular division).
        inflow_pool: Accumulated HP mass recycled from boundary overflow.
        archetype: The EnemyArchetype this grid represents.
    """

    # Configuration
    num_tracks: int = 12
    num_bins: int = 5
    bin_width: float = 4.0

    # State
    cells: np.ndarray = field(
        default_factory=lambda: np.zeros((12, 4), dtype=np.float64)
    )
    center_mass: float = 0.0
    inflow_pool: float = 0.0

    # Archetype
    archetype: EnemyArchetype | None = None

    @property
    def num_ring_bins(self) -> int:
        """Number of ring bins (excludes the center cell)."""
        return self.num_bins - 1

    @property
    def max_range(self) -> float:
        """Maximum simulation range in meters."""
        return self.num_bins * self.bin_width

    @property
    def total_mass(self) -> float:
        """Total HP mass currently in the grid (excluding inflow pool)."""
        return float(np.sum(self.cells)) + self.center_mass

    @property
    def total_mass_with_pool(self) -> float:
        """Total HP mass including the inflow pool."""
        return self.total_mass + self.inflow_pool

    def get_bin_outer_radius(self, bin_index: int) -> float:
        """Get the outer radius of a radial bin in meters.

        Bin 0 (center) has outer radius = bin_width / 2.
        Ring bins 1-4 have outer radius = (bin_index + 0.5) * bin_width.
        """
        if bin_index == 0:
            return self.bin_width / 2.0
        return (bin_index + 0.5) * self.bin_width

    def get_bin_inner_radius(self, bin_index: int) -> float:
        """Get the inner radius of a radial bin in meters.

        Bin 0 (center) has inner radius = 0.
        Ring bins 1-4 have inner radius = (bin_index - 0.5) * bin_width.
        """
        if bin_index == 0:
            return 0.0
        return (bin_index - 0.5) * self.bin_width

    def get_bin_center_radius(self, bin_index: int) -> float:
        """Get the center radius of a radial bin in meters.

        Bin 0 (center) has center radius = 0.
        Ring bins 1-4 have center radius = bin_index * bin_width.
        """
        if bin_index == 0:
            return 0.0
        return bin_index * self.bin_width

    def get_track_angle(self, track_index: int) -> float:
        """Get the center angle of an angular track in radians.

        Track 0 is along the positive x-axis, going counter-clockwise.
        """
        return (track_index + 0.5) * (2.0 * np.pi / self.num_tracks)

    def reset(self) -> None:
        """Reset all cells, center mass, and the inflow pool to zero."""
        self.cells.fill(0.0)
        self.center_mass = 0.0
        self.inflow_pool = 0.0

    def __repr__(self) -> str:
        return (
            f"TPGDGrid({self.archetype.name if self.archetype else 'unknown'}, "
            f"total_mass={self.total_mass:.2f}, "
            f"center={self.center_mass:.2f}, "
            f"pool={self.inflow_pool:.2f})"
        )


@dataclass
class PlayerComponent(Component):
    """Represents the player in the simulation.

    The player sits at the center of the TPGD polar grid.
    Player movement causes all enemy grids to be remapped.

    Attributes:
        position: Current world position in meters.
        velocity: Current velocity in meters/second.
        hp: Current hit points.
        max_hp: Maximum hit points.
        flee_speed: Speed used by AI flee system (m/s).
    """

    position: Vector2 = field(default_factory=lambda: Vector2(0.0, 0.0))
    velocity: Vector2 = field(default_factory=lambda: Vector2(0.0, 0.0))
    hp: float = 100.0
    max_hp: float = 100.0
    flee_speed: float = 5.0

    @property
    def is_alive(self) -> bool:
        return self.hp > 0.0

    @property
    def hp_ratio(self) -> float:
        return self.hp / self.max_hp if self.max_hp > 0 else 0.0

    def reset(self) -> None:
        self.position = Vector2(0.0, 0.0)
        self.velocity = Vector2(0.0, 0.0)
        self.hp = self.max_hp

    def __repr__(self) -> str:
        return (
            f"PlayerComponent(pos={self.position}, "
            f"hp={self.hp:.1f}/{self.max_hp:.1f})"
        )


@dataclass
class WeaponComponent(Component):
    """A weapon that damages enemy mass within a radius of the player.

    Each time step, it deals damage_per_second * dt damage to enemy mass
    within its range radius. Damage is distributed per-track based on
    mass concentration — tracks with more mass take more damage.

    The weapon targets the closest tiles first within each track:
    - Center cell (bin 0): always within range if range > 0
    - Ring bins: covered based on range vs bin inner radius

    The arc_degrees controls the angular coverage:
    - 360.0 = full circle (default, AoE)
    - 180.0 = half circle (frontal cone)
    - 90.0 = quarter circle

    Attributes:
        name: Weapon name.
        range: Attack radius in meters (default 4.0).
        damage_per_second: Base DPS (default 50.0).
        arc_degrees: Angular arc of the attack in degrees (default 360.0).
    """

    name: str = "melee"
    range: float = 4.0
    damage_per_second: float = 50.0
    arc_degrees: float = 360.0

    def __repr__(self) -> str:
        return (
            f"WeaponComponent({self.name}, "
            f"range={self.range:.1f}m, "
            f"dps={self.damage_per_second:.1f}, "
            f"arc={self.arc_degrees:.0f}°)"
        )


@dataclass
class RangedWeaponComponent(Component):
    """A precision weapon that hits the closest enemy cell.

    Unlike WeaponComponent (AoE melee), this weapon finds the single
    closest cell with enemy mass and applies all damage to it.
    Search order: center mass first, then ring bin 0 (all tracks),
    then ring bin 1, etc. — inside-out until range is exceeded.

    Attributes:
        name: Weapon name.
        range: Maximum attack range in meters (default 20.0).
        damage_per_second: Base DPS (default 50.0).
    """

    name: str = "ranged"
    range: float = 20.0
    damage_per_second: float = 50.0

    def __repr__(self) -> str:
        return (
            f"RangedWeaponComponent({self.name}, "
            f"range={self.range:.1f}m, "
            f"dps={self.damage_per_second:.1f})"
        )


@dataclass
class LevelComponent(Component):
    """Tracks player XP, level, and DPS multiplier.

    The dps_multiplier is applied to all weapon components' damage_per_second
    when the weapon systems execute. Leveling up increases the multiplier.

    Attributes:
        xp: Current XP accumulated.
        level: Current player level (starts at 1).
        xp_to_next_level: XP required to reach the next level.
        dps_multiplier: Global DPS multiplier applied to all weapons.
    """

    xp: float = 0.0
    level: int = 1
    xp_to_next_level: float = 100.0
    dps_multiplier: float = 1.0

    def __repr__(self) -> str:
        return (
            f"LevelComponent(level={self.level}, "
            f"xp={self.xp:.1f}/{self.xp_to_next_level:.0f}, "
            f"dps_mult={self.dps_multiplier:.2f})"
        )


@dataclass
class SpawnerComponent(Component):
    """Marks a TPGDGrid as a spawner that produces minions.

    The spawner maintains position at hold_bin and periodically
    transfers mass to a target archetype's grid.

    Attributes:
        source_grid: The TPGDGrid this spawner belongs to (its own mass).
        target_grid: The TPGDGrid that receives spawned mass.
        spawn_rate: HP mass spawned per second.
        hold_bin: Radial bin index to maintain position at.
    """

    source_grid: TPGDGrid | None = None
    target_grid: TPGDGrid | None = None
    spawn_rate: float = 5.0
    hold_bin: int = 2

    def __repr__(self) -> str:
        source_name = (
            self.source_grid.archetype.name
            if self.source_grid and self.source_grid.archetype
            else "none"
        )
        target_name = (
            self.target_grid.archetype.name
            if self.target_grid and self.target_grid.archetype
            else "none"
        )
        return (
            f"SpawnerComponent(source={source_name}, target={target_name}, "
            f"spawn_rate={self.spawn_rate:.1f}, "
            f"hold_bin={self.hold_bin})"
        )
