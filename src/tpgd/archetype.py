from dataclasses import dataclass


@dataclass(frozen=True)
class EnemyArchetype:
    """Defines the properties of an enemy type.

    This is NOT a component — it's shared archetype data referenced
    by TPGDGrid components. Multiple grids can share the same archetype.

    Attributes:
        name: Human-readable enemy type name.
        max_hp: Maximum HP of a single enemy unit of this type.
        speed: Movement speed toward the player (meters/second).
        contact_damage: Damage per second when mass is in the center cell.
        inflow_rate: Base mass inflow rate (HP mass / second) at the boundary.
        ranged_damage: Damage per second dealt from range (0 = melee-only).
        ranged_range_bins: Number of ring bins the ranged attack covers
            from outer edge inward. e.g., 3 = bins 1,2,3 (2m to 14m).
            0 = no ranged attack.
        xp_value: XP awarded per unit of HP mass killed (default 1.0).
    """

    name: str
    max_hp: float
    speed: float
    contact_damage: float
    inflow_rate: float
    ranged_damage: float = 0.0
    ranged_range_bins: int = 0
    xp_value: float = 1.0

    def __repr__(self) -> str:
        return (
            f"EnemyArchetype({self.name}, "
            f"max_hp={self.max_hp}, "
            f"speed={self.speed}, "
            f"contact_damage={self.contact_damage}, "
            f"inflow_rate={self.inflow_rate}, "
            f"ranged_damage={self.ranged_damage}, "
            f"ranged_range_bins={self.ranged_range_bins}, "
            f"xp_value={self.xp_value})"
        )
