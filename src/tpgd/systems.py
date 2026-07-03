from __future__ import annotations

import math

import numpy as np

from src.simulation import System, SimulationWorld, Vector2
from .components import (
    LevelComponent,
    TPGDGrid,
    PlayerComponent,
    RangedWeaponComponent,
    SpawnerComponent,
    WeaponComponent,
)


class InflowSystem(System):
    """Pours new enemy mass into the outermost radial bin.

    Each time step, adds (archetype.inflow_rate * dt) HP mass to the
    outermost radial ring bin, distributed uniformly across all angular tracks.

    For ranged archetypes (ranged_damage > 0), inflow is suppressed per-track:
    tracks that already have mass in their ranged bins stop receiving inflow
    (the enemy is "in position" and doesn't need reinforcements there).

    Also drains any accumulated inflow_pool into the grid.
    """

    def execute(self, world: SimulationWorld, dt: float) -> None:
        for grid in world.get_components(TPGDGrid):
            if grid.archetype is None:
                continue

            arch = grid.archetype
            fresh_mass = arch.inflow_rate * dt
            mass_per_track = fresh_mass / grid.num_tracks

            # Check if this is a ranged archetype with per-track suppression
            is_ranged = arch.ranged_damage > 0 and arch.ranged_range_bins > 0

            if is_ranged:
                # Per-track inflow: skip tracks that already have mass in range
                for t in range(grid.num_tracks):
                    mass_in_range = grid.cells[t, : arch.ranged_range_bins].sum()
                    if mass_in_range < 1e-12:
                        grid.cells[t, -1] += mass_per_track
            else:
                # Original behavior: uniform distribution across all tracks
                grid.cells[:, -1] += mass_per_track

            # Drain any recycled mass from the inflow pool (always uniform)
            if grid.inflow_pool > 0:
                pool_per_track = grid.inflow_pool / grid.num_tracks
                grid.cells[:, -1] += pool_per_track
                grid.inflow_pool = 0.0


class MovementRemapSystem(System):
    """Remaps all enemy grids when the player moves.

    The TPGD grid is player-centered. When the player moves by delta,
    the world-space position of each grid cell shifts relative to the
    player's new position.

    This system uses fractional polar remapping:
        1. For each cell, compute its world-space center relative to old player pos
        2. Compute new polar coords (r', theta') relative to new player pos
        3. If r' < bin_width/2, mass goes into center_mass (loses angular info)
        4. Otherwise, distribute mass to the 4 nearest ring cells via bilinear interpolation
        5. Mass pushed beyond max_range is recycled into inflow_pool
        6. Center mass that now has r' > 0 gets distributed uniformly across all tracks

    If the player hasn't moved (delta is near zero), this is a no-op.
    """

    def execute(self, world: SimulationWorld, dt: float) -> None:
        player = world.get_singleton(PlayerComponent)
        if player is None:
            return

        # Player delta since last step
        delta = player.velocity * dt
        if delta.length() < 1e-12:
            return  # No movement, no remapping needed

        for grid in world.get_components(TPGDGrid):
            self._remap_grid(grid, delta)

    def _remap_grid(self, grid: TPGDGrid, delta: "Vector2") -> None:
        """Remap a single grid for a player movement delta."""
        from src.simulation.types import Vector2

        num_tracks = grid.num_tracks
        num_ring_bins = grid.num_ring_bins
        bin_width = grid.bin_width
        max_range = grid.max_range
        center_radius = bin_width / 2.0  # Radius of the center cell

        # Build a new empty grid for ring bins
        new_cells = np.zeros_like(grid.cells)
        new_center_mass = 0.0
        recycled_mass = 0.0

        # Precompute track angles and bin center radii for ring bins (bins 1..num_bins-1)
        track_angles = np.linspace(0, 2 * np.pi, num_tracks, endpoint=False)
        track_angles += np.pi / num_tracks  # center of each track

        # Ring bin center radii: bin 1 center = 1*bin_width, bin 2 center = 2*bin_width, etc.
        ring_center_radii = np.arange(1, num_ring_bins + 1) * bin_width

        # --- Step 1: Remap all ring bin cells ---
        for t in range(num_tracks):
            theta = track_angles[t]
            cos_t = np.cos(theta)
            sin_t = np.sin(theta)

            for b in range(num_ring_bins):
                mass = grid.cells[t, b]
                if mass < 1e-12:
                    continue

                r = ring_center_radii[b]

                # World-space position of this cell center relative to OLD player pos
                world_x = r * cos_t
                world_y = r * sin_t

                # New polar coords relative to NEW player pos
                new_x = world_x - delta.x
                new_y = world_y - delta.y
                new_r = np.sqrt(new_x * new_x + new_y * new_y)
                new_theta = np.arctan2(new_y, new_x)
                if new_theta < 0:
                    new_theta += 2 * np.pi

                # Check if mass is pushed beyond max range
                if new_r >= max_range:
                    recycled_mass += mass
                    continue

                # Check if mass falls into the center cell
                if new_r < center_radius:
                    new_center_mass += mass
                    continue

                # Find ring bin (bins 1..num_bins-1, stored at index 0..num_ring_bins-1)
                new_bin = int((new_r - center_radius) / bin_width)
                new_bin = max(0, min(new_bin, num_ring_bins - 1))

                # Find angular track
                new_track = int(new_theta / (2 * np.pi / num_tracks))
                new_track = new_track % num_tracks

                # Fractional offsets for bilinear interpolation
                r_inner = center_radius + new_bin * bin_width
                r_frac = (new_r - r_inner) / bin_width
                r_frac = max(0.0, min(1.0, r_frac))

                theta_frac = (
                    (new_theta % (2 * np.pi / num_tracks))
                    / (2 * np.pi / num_tracks)
                )

                # Distribute mass to 4 nearest cells
                t0 = new_track
                t1 = (new_track + 1) % num_tracks
                b0 = new_bin
                b1 = min(new_bin + 1, num_ring_bins - 1)

                w00 = (1.0 - r_frac) * (1.0 - theta_frac)
                w01 = (1.0 - r_frac) * theta_frac
                w10 = r_frac * (1.0 - theta_frac)
                w11 = r_frac * theta_frac

                new_cells[t0, b0] += mass * w00
                new_cells[t1, b0] += mass * w01
                new_cells[t0, b1] += mass * w10
                new_cells[t1, b1] += mass * w11

        # --- Step 2: Remap center mass ---
        if grid.center_mass > 0:
            new_r = delta.length()
            new_theta = np.arctan2(-delta.y, -delta.x)
            if new_theta < 0:
                new_theta += 2 * np.pi

            if new_r >= max_range:
                recycled_mass += grid.center_mass
            elif new_r < center_radius:
                new_center_mass += grid.center_mass
            else:
                mass_per_track = grid.center_mass / num_tracks

                new_bin = int((new_r - center_radius) / bin_width)
                new_bin = max(0, min(new_bin, num_ring_bins - 1))

                r_inner = center_radius + new_bin * bin_width
                r_frac = (new_r - r_inner) / bin_width
                r_frac = max(0.0, min(1.0, r_frac))

                for t in range(num_tracks):
                    b0 = new_bin
                    b1 = min(new_bin + 1, num_ring_bins - 1)
                    new_cells[t, b0] += mass_per_track * (1.0 - r_frac)
                    new_cells[t, b1] += mass_per_track * r_frac

        grid.cells = new_cells
        grid.center_mass = new_center_mass
        grid.inflow_pool += recycled_mass


class EnemyAdvanceSystem(System):
    """Advances enemy mass inward toward the player.

    Each time step, enemy mass moves inward by (archetype.speed * dt) meters.
    Mass is transferred fractionally between radial bins.

    Mass that reaches the center cell (bin 0) loses angular information
    and accumulates in center_mass. This represents enemies that have
    reached melee range of the player.
    """

    def execute(self, world: SimulationWorld, dt: float) -> None:
        for grid in world.get_components(TPGDGrid):
            if grid.archetype is None:
                continue
            self._advance_grid(grid, dt)

    def _advance_grid(self, grid: TPGDGrid, dt: float) -> None:
        """Advance a single grid inward."""
        speed = grid.archetype.speed
        if speed < 1e-12:
            return

        advance_distance = speed * dt
        if advance_distance < 1e-12:
            return

        bin_width = grid.bin_width
        num_ring_bins = grid.num_ring_bins
        num_tracks = grid.num_tracks
        center_radius = bin_width / 2.0

        advance_bins = advance_distance / bin_width

        if advance_bins >= 1.0:
            shift = int(advance_bins)
            frac = advance_bins - shift

            new_cells = np.zeros_like(grid.cells)
            new_center_mass = grid.center_mass

            for t in range(num_tracks):
                for b in range(num_ring_bins):
                    mass = grid.cells[t, b]
                    if mass < 1e-12:
                        continue

                    target_bin = b - shift
                    if target_bin < 0:
                        new_center_mass += mass
                    elif target_bin >= num_ring_bins:
                        grid.inflow_pool += mass
                    else:
                        new_cells[t, target_bin] += mass * (1.0 - frac)
                        if target_bin > 0:
                            new_cells[t, target_bin - 1] += mass * frac
                        else:
                            new_center_mass += mass * frac

            grid.cells = new_cells
            grid.center_mass = new_center_mass

        else:
            frac = advance_bins
            new_cells = grid.cells.copy()
            new_center_mass = grid.center_mass

            for t in range(num_tracks):
                mass_transfer = grid.cells[t, 0] * frac
                new_cells[t, 0] -= mass_transfer
                new_center_mass += mass_transfer

            for t in range(num_tracks):
                for b in range(1, num_ring_bins):
                    mass_transfer = grid.cells[t, b] * frac
                    new_cells[t, b] -= mass_transfer
                    new_cells[t, b - 1] += mass_transfer

            grid.cells = new_cells
            grid.center_mass = new_center_mass


class PlayerMovementSystem(System):
    """Updates player position from velocity."""

    def execute(self, world: SimulationWorld, dt: float) -> None:
        player = world.get_singleton(PlayerComponent)
        if player is None:
            return

        player.position += player.velocity * dt


class MeleeWeaponSystem(System):
    """A melee weapon that damages enemy mass within range.

    This weapon deals area-of-effect damage within its range radius,
    centered on the player. Key behaviors:

    1. Range maps to radial bins properly — longer range hits more bins.
    2. Damage is distributed per-track based on mass concentration.
       Tracks with more mass take more damage (natural focus fire).
    3. Within each track, damage is applied from inside out:
       center mass first, then ring bin 0, then ring bin 1, etc.
    4. arc_degrees controls the angular coverage (360 = full circle).

    The weapon deals damage_per_second * dt total damage, split
    proportionally across tracks based on each track's targetable mass.

    XP is awarded for each unit of damage dealt, scaled by the
    archetype's xp_value and the distance multiplier.
    """

    def execute(self, world: SimulationWorld, dt: float) -> None:
        weapons = world.get_components(WeaponComponent)
        if not weapons:
            return

        grids = world.get_components(TPGDGrid)
        if not grids:
            return

        level = world.get_singleton(LevelComponent)

        for weapon in weapons:
            self._apply_weapon_damage(weapon, grids, dt, level)

    def _get_bin_coverage(
        self, weapon_range: float, bin_width: float
    ) -> tuple[bool, list[float]]:
        center_radius = bin_width / 2.0
        center_in_range = weapon_range > 0

        ring_coverage = []
        for k in range(20):
            inner_radius = center_radius + k * bin_width
            if weapon_range <= inner_radius:
                break
            coverage = min(1.0, (weapon_range - inner_radius) / bin_width)
            ring_coverage.append(coverage)

        return center_in_range, ring_coverage

    def _get_tracks_in_arc(
        self, num_tracks: int, arc_degrees: float
    ) -> list[int]:
        if arc_degrees >= 360.0 - 1e-12:
            return list(range(num_tracks))

        degrees_per_track = 360.0 / num_tracks
        half_tracks = int(arc_degrees / (2.0 * degrees_per_track))

        tracks = []
        for offset in range(-half_tracks, half_tracks + 1):
            tracks.append(offset % num_tracks)

        return tracks

    def _distance_multiplier(self, bin_index: int, is_center: bool) -> float:
        """Distance-based XP multiplier.

        Closer enemies give more XP:
            Center: 1.0x
            Ring bin 0: 0.8x
            Ring bin 1: 0.6x
            Ring bin 2: 0.4x
            Ring bin 3: 0.2x
        """
        if is_center:
            return 1.0
        return max(0.1, 1.0 - (bin_index + 1) * 0.2)

    def _award_xp(
        self, level: LevelComponent | None, grid: TPGDGrid,
        damage: float, bin_index: int, is_center: bool,
    ) -> None:
        """Award XP for damage dealt to a cell."""
        if level is None or grid.archetype is None:
            return
        if grid.archetype.xp_value < 1e-12 or damage < 1e-12:
            return
        mult = self._distance_multiplier(bin_index, is_center)
        level.xp += damage * grid.archetype.xp_value * mult

    def _apply_weapon_damage(
        self, weapon: WeaponComponent, grids: list[TPGDGrid], dt: float,
        level: LevelComponent | None = None,
    ) -> None:
        """Apply weapon damage with per-track distribution.

        Damage is distributed per-track based on mass concentration.
        Within each track, damage is applied from inside out:
        center mass first, then ring bin 0, then ring bin 1, etc.
        Center mass is shared equally across tracks — each track gets
        an equal share of the center mass as its damage cap.

        XP is awarded for each unit of damage dealt, scaled by the
        archetype's xp_value and the distance multiplier.
        """
        bin_width = grids[0].bin_width if grids else 4.0
        weapon_range = weapon.range
        num_tracks = grids[0].num_tracks

        total_damage = weapon.damage_per_second * dt
        if total_damage < 1e-12:
            return

        center_in_range, ring_coverage = self._get_bin_coverage(
            weapon_range, bin_width
        )

        active_tracks = self._get_tracks_in_arc(num_tracks, weapon.arc_degrees)

        # Pre-calculate center share per track
        center_share = {}
        for grid in grids:
            share = grid.center_mass / num_tracks
            for t in active_tracks:
                center_share[(id(grid), t)] = share

        # Calculate targetable mass per track across all grids
        track_mass = [0.0] * num_tracks

        for grid in grids:
            if center_in_range:
                for t in active_tracks:
                    track_mass[t] += center_share[(id(grid), t)]

            for b, coverage in enumerate(ring_coverage):
                if b >= grid.num_ring_bins:
                    break
                if coverage > 0:
                    for t in active_tracks:
                        track_mass[t] += grid.cells[t, b] * coverage

        total_targetable = sum(track_mass)
        if total_targetable < 1e-12:
            return

        # Apply damage per track
        for t in active_tracks:
            if track_mass[t] < 1e-12:
                continue

            track_damage = total_damage * (track_mass[t] / total_targetable)
            if track_damage < 1e-12:
                continue

            remaining = track_damage

            for grid in grids:
                if remaining < 1e-12:
                    break

                # Damage center mass first (equal share per track)
                key = (id(grid), t)
                if center_in_range and center_share[key] > 0:
                    dmg = min(remaining, center_share[key])
                    center_share[key] -= dmg
                    grid.center_mass -= dmg
                    remaining -= dmg
                    self._award_xp(level, grid, dmg, 0, True)

                # Damage ring bins from inside out
                for b, coverage in enumerate(ring_coverage):
                    if remaining < 1e-12:
                        break
                    if b >= grid.num_ring_bins:
                        break
                    if coverage <= 0:
                        continue

                    bin_mass = grid.cells[t, b]
                    if bin_mass <= 0:
                        continue

                    targetable_bin_mass = bin_mass * coverage
                    dmg = min(remaining, targetable_bin_mass)
                    grid.cells[t, b] -= dmg
                    remaining -= dmg
                    self._award_xp(level, grid, dmg, b, False)


class AIFleeSystem(System):
    """Dummy AI that moves the player away from the closest enemy mass.

    For each enemy archetype (TPGDGrid), the system computes a mass-weighted
    direction vector by summing mass across all radial bins per angular track.
    The track with the highest total mass (across all archetypes) is the
    "closest enemy" direction. The player's velocity is set to flee directly
    away from that direction at flee_speed.

    If there is no enemy mass anywhere, the player's velocity is set to zero.
    """

    def execute(self, world: SimulationWorld, dt: float) -> None:
        player = world.get_singleton(PlayerComponent)
        if player is None:
            return

        grids = world.get_components(TPGDGrid)
        if not grids:
            player.velocity = Vector2(0.0, 0.0)
            return

        num_tracks = grids[0].num_tracks

        # Sum mass per track across all archetypes
        mass_per_track = np.zeros(num_tracks, dtype=np.float64)
        for grid in grids:
            # Sum across all radial bins for each track
            mass_per_track += grid.cells.sum(axis=1)
            # Center mass has no angular info — distribute evenly
            mass_per_track += grid.center_mass / num_tracks

        # Find the track with the most mass
        max_mass = mass_per_track.max()
        min_mass = mass_per_track.min()
        if max_mass < 1e-12:
            player.velocity = Vector2(0.0, 0.0)
            return

        # If all tracks have equal mass, no dominant direction
        if max_mass - min_mass < 1e-12:
            player.velocity = Vector2(0.0, 0.0)
            return

        # The "closest enemy" direction is the angle of the track with most mass
        threat_track = int(mass_per_track.argmax())
        threat_angle = grids[0].get_track_angle(threat_track)

        # Flee in the opposite direction
        flee_angle = threat_angle + math.pi  # 180deg away

        player.velocity = Vector2.from_polar(player.flee_speed, flee_angle)


class ContactDamageSystem(System):
    """Applies contact damage to the player from enemy mass in the center cell.

    For each TPGDGrid with center_mass > 0, deals
    (archetype.contact_damage * dt) damage to the player.
    Damage is a flat rate per archetype — it does not scale with
    the amount of center mass (one enemy or many, same contact DPS).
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


class RangedDamageSystem(System):
    """Applies ranged damage to the player from enemy mass at range.

    For each TPGDGrid with ranged_damage > 0, sums mass in the
    first `ranged_range_bins` ring bins and deals damage proportional
    to the mass fraction present.

    Damage formula:
        damage = ranged_damage * dt * mass_fraction

    Where mass_fraction = min(1.0, mass_in_range / archetype.max_hp).
    Full damage is dealt when at least one enemy's worth of HP mass
    is in range; less mass scales damage down proportionally.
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
            mass_in_range = grid.cells[:, : arch.ranged_range_bins].sum()
            if mass_in_range < 1e-12:
                continue

            # Normalize: full damage when at least one enemy's worth of mass is in range
            mass_fraction = min(1.0, mass_in_range / arch.max_hp)
            damage = arch.ranged_damage * dt * mass_fraction

            player.hp -= damage


class SpawnerSystem(System):
    """Handles spawner behavior: range maintenance + spawning.

    The SpawnerComponent stores a reference to its own grid (source_grid)
    and the target grid that receives spawned mass.

    Runs AFTER EnemyAdvanceSystem:
    1. For each track, correct mass position to hold_bin
       - Mass in bins < hold_bin -> push outward to hold_bin
       - Mass in bins > hold_bin -> pull inward to hold_bin
    2. Transfer spawn_rate * dt mass to target grid's outermost bin
       distributed uniformly across all tracks
    """

    def execute(self, world: SimulationWorld, dt: float) -> None:
        for spawner in world.get_components(SpawnerComponent):
            if spawner.source_grid is None or spawner.target_grid is None:
                continue

            self._maintain_range(spawner.source_grid, spawner)
            self._spawn(spawner, dt)

    def _maintain_range(self, grid: TPGDGrid, spawner: SpawnerComponent) -> None:
        """Pull mass back to hold_bin if it drifted too far or too close."""
        hold = spawner.hold_bin
        for t in range(grid.num_tracks):
            # Mass that advanced past hold_bin -> push back to hold_bin
            for b in range(hold):
                if grid.cells[t, b] > 1e-12:
                    grid.cells[t, hold] += grid.cells[t, b]
                    grid.cells[t, b] = 0.0

            # Mass that drifted outward past hold_bin -> pull back to hold_bin
            for b in range(hold + 1, grid.num_ring_bins):
                if grid.cells[t, b] > 1e-12:
                    grid.cells[t, hold] += grid.cells[t, b]
                    grid.cells[t, b] = 0.0

    def _spawn(self, spawner: SpawnerComponent, dt: float) -> None:
        """Transfer mass to target grid."""
        total_spawn = spawner.spawn_rate * dt
        if total_spawn < 1e-12:
            return

        # Distribute spawned mass uniformly across target grid's outermost bin
        mass_per_track = total_spawn / spawner.target_grid.num_tracks
        spawner.target_grid.cells[:, -1] += mass_per_track


class RangedWeaponSystem(System):
    """A precision weapon that hits the closest enemy cell.

    Unlike MeleeWeaponSystem (AoE), this weapon finds the single closest
    cell with enemy mass and applies all damage_per_second * dt to it.
    Search order (inside-out):
    1. Center mass (radius 0) — if range > 0
    2. Ring bin 0 (radius 2m) — across all tracks, all grids
    3. Ring bin 1 (radius 6m) — across all tracks, all grids
    4. ... until range is exceeded

    This is a single-target precision weapon — like a sniper or bullet.
    """

    def execute(self, world: SimulationWorld, dt: float) -> None:
        weapons = world.get_components(RangedWeaponComponent)
        if not weapons:
            return

        grids = world.get_components(TPGDGrid)
        if not grids:
            return

        level = world.get_singleton(LevelComponent)

        for weapon in weapons:
            self._apply_precision_damage(weapon, grids, dt, level)

    def _find_closest_cell(
        self, weapon_range: float, grids: list[TPGDGrid]
    ) -> tuple[TPGDGrid, int | None, int | None, bool] | None:
        """Find the closest cell with mass within range.

        Search order (inside-out):
        1. Center mass — if range > 0
        2. Ring bin 0, then ring bin 1, etc. — across all tracks and grids

        Returns:
            (grid, track, bin_index, is_center) or None if no mass in range.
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

    def _apply_precision_damage(
        self, weapon: RangedWeaponComponent, grids: list[TPGDGrid], dt: float,
        level: LevelComponent | None = None,
    ) -> None:
        """Apply all damage to the single closest cell and award XP."""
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

        # Award XP for damage dealt
        if level is not None and grid.archetype is not None and grid.archetype.xp_value >= 1e-12 and dmg >= 1e-12:
            mult = 1.0 if is_center else max(0.1, 1.0 - (bin_idx + 1) * 0.2)
            level.xp += dmg * grid.archetype.xp_value * mult


class LevelUpSystem(System):
    """Checks if the player has enough XP to level up and applies DPS multiplier.

    Level-up formula:
        - XP threshold: level * 100 (level 1->2 needs 100 XP, level 2->3 needs 200, etc.)
        - DPS multiplier: 1.0 + (level - 1) * 0.10 (+10% per level)

    The dps_multiplier is read by weapon systems to scale damage_per_second.
    Multiple level-ups can happen in a single step if enough XP was earned.
    """

    def execute(self, world: SimulationWorld, dt: float) -> None:
        level = world.get_singleton(LevelComponent)
        if level is None:
            return

        while level.xp >= level.xp_to_next_level:
            level.xp -= level.xp_to_next_level
            level.level += 1
            level.xp_to_next_level = level.level * 100.0
            level.dps_multiplier = 1.0 + (level.level - 1) * 0.10
