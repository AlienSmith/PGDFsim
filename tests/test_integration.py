"""Integration tests for the full TPGD simulation pipeline."""

import numpy as np
import pytest

from src.simulation import SimulationWorld, Vector2
from src.tpgd import (
    EnemyArchetype,
    TPGDGrid,
    PlayerComponent,
    InflowSystem,
    MovementRemapSystem,
    EnemyAdvanceSystem,
    PlayerMovementSystem,
)


@pytest.fixture
def full_world():
    """Create a world with player and multiple enemy archetypes."""
    world = SimulationWorld()

    # Player
    world.add_component(PlayerComponent())

    # Enemy archetypes
    archetypes = [
        EnemyArchetype("zombie", max_hp=10.0, speed=2.0, contact_damage=5.0, inflow_rate=10.0),
        EnemyArchetype("bat", max_hp=5.0, speed=4.0, contact_damage=2.0, inflow_rate=8.0),
        EnemyArchetype("tank", max_hp=50.0, speed=0.8, contact_damage=15.0, inflow_rate=3.0),
    ]

    for arch in archetypes:
        world.add_component(TPGDGrid(archetype=arch))

    # Systems in execution order
    world.add_system(PlayerMovementSystem())
    world.add_system(InflowSystem())
    world.add_system(MovementRemapSystem())
    world.add_system(EnemyAdvanceSystem())

    return world


class TestFullSimulation:
    def test_simulation_runs(self, full_world):
        """Basic smoke test: simulation runs without errors."""
        for _ in range(10):
            full_world.step(1 / 60)
        assert full_world.time == pytest.approx(10 / 60)

    def test_mass_conservation_without_movement(self, full_world):
        """Without player movement, total mass should be conserved."""
        grids = full_world.get_components(TPGDGrid)
        initial_masses = [g.total_mass + g.inflow_pool for g in grids]

        # Run 10 steps with no player movement
        for _ in range(10):
            full_world.step(1.0)

        # Each grid should have gained mass from inflow
        for i, grid in enumerate(grids):
            current = grid.total_mass + grid.inflow_pool
            expected = initial_masses[i] + grid.archetype.inflow_rate * 10.0
            assert current == pytest.approx(expected, abs=0.01)

    def test_mass_conservation_with_movement(self, full_world):
        """With player movement, total mass (cells + center + pool) should be conserved."""
        player = full_world.get_singleton(PlayerComponent)
        grids = full_world.get_components(TPGDGrid)

        # Pre-fill some mass
        for grid in grids:
            grid.cells[:, :] = 50.0

        initial_totals = [g.total_mass + g.inflow_pool for g in grids]

        # Move player around
        for step in range(20):
            # Zigzag movement
            if step % 4 < 2:
                player.velocity = Vector2(5.0, 0.0)
            else:
                player.velocity = Vector2(-3.0, 4.0)
            full_world.step(1.0)

        # Mass should be conserved per grid (inflow adds, but we check cells+center+pool)
        for i, grid in enumerate(grids):
            total = grid.total_mass + grid.inflow_pool
            # Total should be >= initial (inflow adds mass)
            assert total >= initial_totals[i] - 0.01

    def test_enemy_advance_reaches_center(self, full_world):
        """Enemies advancing inward should eventually reach the center."""
        grid = full_world.get_components(TPGDGrid)[0]  # zombie grid
        grid.archetype = EnemyArchetype(
            "fast_zombie", max_hp=10, speed=10.0,
            contact_damage=5, inflow_rate=0
        )

        # Place mass in outermost ring bin (index 3)
        grid.cells[0, 3] = 100.0

        # Advance for 2 seconds (20 meters at 10 m/s = 5 bins)
        for _ in range(2):
            full_world.step(1.0)

        # Mass should be in center
        assert grid.center_mass > 0.0

    def test_multiple_archetypes_independent(self, full_world):
        """Each archetype grid should evolve independently."""
        grids = full_world.get_components(TPGDGrid)

        # Run simulation
        for _ in range(60):
            full_world.step(1.0)

        # Each grid should have different mass based on its inflow_rate
        masses = [g.total_mass for g in grids]
        # zombie (10.0) > bat (8.0) > tank (3.0)
        assert masses[0] > masses[1] > masses[2]

    def test_player_stationary_mass_builds_up(self, full_world):
        """With stationary player, mass should build up (inflow > advance)."""
        grid = full_world.get_components(TPGDGrid)[0]

        for _ in range(10):
            full_world.step(1.0)

        # Total mass should have increased from inflow
        assert grid.total_mass > 0.0
        # The outermost ring bin should have mass
        assert grid.cells[:, -1].sum() > 0.0

    def test_movement_remap_distributes_mass(self, full_world):
        """Player movement should redistribute mass across tracks."""
        player = full_world.get_singleton(PlayerComponent)
        grid = full_world.get_components(TPGDGrid)[0]

        # Fill one track with mass
        grid.cells[0, :] = 100.0

        # Move player
        player.velocity = Vector2(10.0, 0.0)
        full_world.step(1.0)

        # Mass should be spread across multiple tracks now
        non_zero_tracks = np.count_nonzero(grid.cells.sum(axis=1))
        assert non_zero_tracks > 1

    def test_center_mass_wrap_around(self, full_world):
        """Mass flowing through center should emerge on the opposite side."""
        player = full_world.get_singleton(PlayerComponent)
        grid = full_world.get_components(TPGDGrid)[0]

        # Put mass in center
        grid.center_mass = 100.0

        # Move player right — center mass is now behind the player (to the left)
        # It should emerge into ring bins on the left side
        player.velocity = Vector2(5.0, 0.0)
        full_world.step(1.0)

        # Center mass should have emerged (some may remain if delta is small)
        assert grid.center_mass < 100.0
        # Total conserved (inflow also adds mass during step)
        # inflow_rate=10 * dt=1.0 = 10 mass added
        total = grid.total_mass + grid.inflow_pool
        assert total == pytest.approx(110.0)
