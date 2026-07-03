import numpy as np
import pytest

from src.simulation import SimulationWorld, Vector2
from src.tpgd import (
    EnemyArchetype,
    LevelComponent,
    LevelUpSystem,
    TPGDGrid,
    PlayerComponent,
    RangedWeaponComponent,
    SpawnerComponent,
    WeaponComponent,
    InflowSystem,
    MovementRemapSystem,
    EnemyAdvanceSystem,
    PlayerMovementSystem,
    MeleeWeaponSystem,
    AIFleeSystem,
    ContactDamageSystem,
    RangedDamageSystem,
    RangedWeaponSystem,
    SpawnerSystem,
)


@pytest.fixture
def zombie_archetype():
    return EnemyArchetype(
        name="zombie",
        max_hp=10.0,
        speed=2.0,
        contact_damage=5.0,
        inflow_rate=10.0,
    )


@pytest.fixture
def basic_world(zombie_archetype):
    world = SimulationWorld()
    world.add_component(PlayerComponent())
    world.add_component(TPGDGrid(archetype=zombie_archetype))
    return world


class TestTPGDGrid:
    def test_creation(self, zombie_archetype):
        grid = TPGDGrid(archetype=zombie_archetype)
        assert grid.cells.shape == (12, 4)  # 12 tracks, 4 ring bins
        assert grid.num_ring_bins == 4
        assert grid.total_mass == 0.0
        assert grid.center_mass == 0.0
        assert grid.inflow_pool == 0.0
        assert grid.max_range == 20.0
        assert grid.num_tracks == 12
        assert grid.num_bins == 5
        assert grid.bin_width == 4.0

    def test_reset(self, zombie_archetype):
        grid = TPGDGrid(archetype=zombie_archetype)
        grid.cells[0, 0] = 100.0
        grid.center_mass = 50.0
        grid.inflow_pool = 25.0
        grid.reset()
        assert grid.total_mass == 0.0
        assert grid.center_mass == 0.0
        assert grid.inflow_pool == 0.0

    def test_bin_radii(self, zombie_archetype):
        grid = TPGDGrid(archetype=zombie_archetype)
        # Center cell
        assert grid.get_bin_inner_radius(0) == 0.0
        assert grid.get_bin_outer_radius(0) == 2.0  # bin_width / 2
        assert grid.get_bin_center_radius(0) == 0.0
        # Ring bin 1
        assert grid.get_bin_inner_radius(1) == 2.0
        assert grid.get_bin_outer_radius(1) == 6.0
        assert grid.get_bin_center_radius(1) == 4.0
        # Ring bin 4 (outermost)
        assert grid.get_bin_inner_radius(4) == 14.0
        assert grid.get_bin_outer_radius(4) == 18.0
        assert grid.get_bin_center_radius(4) == 16.0

    def test_track_angle(self, zombie_archetype):
        grid = TPGDGrid(archetype=zombie_archetype)
        # Track 0 center should be at 15° (π/12)
        assert abs(grid.get_track_angle(0) - np.pi / 12) < 1e-12
        # Track 6 should be opposite (π + π/12)
        assert abs(grid.get_track_angle(6) - (np.pi + np.pi / 12)) < 1e-12


class TestInflowSystem:
    def test_inflow_adds_mass(self, basic_world):
        system = InflowSystem()
        grid = basic_world.get_singleton(TPGDGrid)
        initial_mass = grid.total_mass

        system.execute(basic_world, 1.0)

        # inflow_rate = 10.0, dt = 1.0, so 10 mass added
        assert grid.total_mass == pytest.approx(initial_mass + 10.0)
        # All mass should be in the outermost ring bin
        assert grid.cells[:, -1].sum() == pytest.approx(10.0)

    def test_inflow_uniform_distribution(self, basic_world):
        system = InflowSystem()
        grid = basic_world.get_singleton(TPGDGrid)

        system.execute(basic_world, 1.0)

        # Each track should have equal mass in the outermost bin
        mass_per_track = grid.cells[:, -1]
        assert np.allclose(mass_per_track, 10.0 / 12)

    def test_inflow_scales_with_dt(self, basic_world):
        system = InflowSystem()
        grid = basic_world.get_singleton(TPGDGrid)

        system.execute(basic_world, 0.5)
        assert grid.total_mass == pytest.approx(5.0)

    def test_inflow_drains_pool(self, basic_world):
        system = InflowSystem()
        grid = basic_world.get_singleton(TPGDGrid)
        grid.inflow_pool = 24.0

        system.execute(basic_world, 1.0)

        # Pool should be drained into the grid
        assert grid.inflow_pool == pytest.approx(0.0)
        # 10 from fresh inflow + 24 from pool = 34 total
        assert grid.total_mass == pytest.approx(34.0)


class TestMovementRemapSystem:
    def test_no_movement_no_change(self, basic_world):
        system = MovementRemapSystem()
        grid = basic_world.get_singleton(TPGDGrid)
        grid.cells[0, 1] = 100.0  # Some mass in track 0, ring bin 1

        system.execute(basic_world, 1.0)

        # Player hasn't moved, so no remapping
        assert grid.total_mass == pytest.approx(100.0)

    def test_movement_conserves_mass(self, basic_world):
        system = MovementRemapSystem()
        player = basic_world.get_singleton(PlayerComponent)
        grid = basic_world.get_singleton(TPGDGrid)

        # Fill all cells with some mass
        grid.cells[:, :] = 10.0
        initial_total = grid.total_mass

        # Move player diagonally
        player.velocity = Vector2(3.0, 4.0)
        system.execute(basic_world, 1.0)

        # Total mass (cells + center + pool) should be conserved
        total = grid.total_mass + grid.inflow_pool
        assert total == pytest.approx(initial_total)

    def test_mass_enters_center(self, basic_world):
        """Mass that ends up within center_radius should go to center_mass."""
        system = MovementRemapSystem()
        player = basic_world.get_singleton(PlayerComponent)
        grid = basic_world.get_singleton(TPGDGrid)

        # Place mass in ring bin 1 (center radius = 4.0, inner = 2.0)
        grid.cells[0, 0] = 100.0

        # Move player toward the mass so it enters the center
        # Mass is at (4.0, 0) relative to player. Move player right by 3.0
        # New position: (4.0 - 3.0, 0) = (1.0, 0) which is < center_radius (2.0)
        player.velocity = Vector2(3.0, 0.0)
        system.execute(basic_world, 1.0)

        assert grid.center_mass > 0.0
        total = grid.total_mass + grid.inflow_pool
        assert total == pytest.approx(100.0)

    def test_center_mass_emerges(self, basic_world):
        """Center mass should distribute uniformly when player moves away."""
        system = MovementRemapSystem()
        player = basic_world.get_singleton(PlayerComponent)
        grid = basic_world.get_singleton(TPGDGrid)

        # Put mass in center
        grid.center_mass = 100.0

        # Move player left — center mass is now at (3.0, 0) relative to new pos
        # 3.0 > center_radius (2.0), so it emerges into ring bins
        player.velocity = Vector2(-3.0, 0.0)
        system.execute(basic_world, 1.0)

        assert grid.center_mass == pytest.approx(0.0)
        assert grid.total_mass > 0.0
        total = grid.total_mass + grid.inflow_pool
        assert total == pytest.approx(100.0)


class TestEnemyAdvanceSystem:
    def test_advance_moves_mass_inward(self, basic_world):
        system = EnemyAdvanceSystem()
        grid = basic_world.get_singleton(TPGDGrid)

        # Place mass in outermost ring bin (index 3)
        grid.cells[0, 3] = 100.0

        # Advance for 1 second at speed 2.0 m/s
        # 2.0 m/s * 1.0 s = 2.0 meters = 0.5 bins
        system.execute(basic_world, 1.0)

        # Mass should have moved inward
        assert grid.cells[0, 3] < 100.0  # Less in outer bin
        assert grid.cells[0, 2] > 0.0  # Some in inner bin
        assert grid.total_mass == pytest.approx(100.0)

    def test_advance_conserves_mass(self, basic_world):
        system = EnemyAdvanceSystem()
        grid = basic_world.get_singleton(TPGDGrid)

        # Distribute mass across all ring bins
        for b in range(4):
            grid.cells[:, b] = 25.0
        initial_total = grid.total_mass

        system.execute(basic_world, 1.0)

        assert grid.total_mass == pytest.approx(initial_total)

    def test_advance_to_center(self, basic_world):
        """Mass advancing from ring bin 1 should enter center_mass."""
        system = EnemyAdvanceSystem()
        grid = basic_world.get_singleton(TPGDGrid)

        # Place mass in ring bin 1 (index 0, inner radius 2.0)
        grid.cells[0, 0] = 100.0

        # Advance enough to reach center: speed=2.0, dt=2.0 => 4.0 meters = 1 bin
        system.execute(basic_world, 2.0)

        # Mass should be in center
        assert grid.center_mass > 0.0
        assert grid.total_mass == pytest.approx(100.0)

    def test_no_advance_for_zero_speed(self, basic_world):
        grid = basic_world.get_singleton(TPGDGrid)
        grid.archetype = EnemyArchetype(
            name="stationary", max_hp=10, speed=0.0,
            contact_damage=5, inflow_rate=10
        )
        grid.cells[0, 3] = 100.0

        system = EnemyAdvanceSystem()
        system.execute(basic_world, 1.0)

        # No movement, mass should stay
        assert grid.cells[0, 3] == pytest.approx(100.0)


class TestPlayerMovementSystem:
    def test_player_moves(self, basic_world):
        system = PlayerMovementSystem()
        player = basic_world.get_singleton(PlayerComponent)
        player.velocity = Vector2(5.0, 0.0)

        system.execute(basic_world, 1.0)

        assert player.position.x == pytest.approx(5.0)
        assert player.position.y == pytest.approx(0.0)

    def test_player_velocity_integration(self, basic_world):
        system = PlayerMovementSystem()
        player = basic_world.get_singleton(PlayerComponent)
        player.velocity = Vector2(3.0, 4.0)

        system.execute(basic_world, 2.0)

        assert player.position.x == pytest.approx(6.0)
        assert player.position.y == pytest.approx(8.0)

    def test_no_velocity_no_movement(self, basic_world):
        system = PlayerMovementSystem()
        player = basic_world.get_singleton(PlayerComponent)

        system.execute(basic_world, 1.0)

        assert player.position == Vector2(0.0, 0.0)


class TestMeleeWeaponSystem:
    """Tests for MeleeWeaponSystem — per-track AoE melee weapon."""

    def test_damages_center_mass(self, basic_world):
        """Weapon should damage center mass (distributed across tracks)."""
        weapon = WeaponComponent(name="test_melee", range=4.0, damage_per_second=50.0)
        basic_world.add_component(weapon)
        system = MeleeWeaponSystem()
        grid = basic_world.get_singleton(TPGDGrid)
        grid.center_mass = 100.0
        system.execute(basic_world, 1.0)
        assert grid.center_mass == pytest.approx(50.0)

    def test_damages_ring_bin0_when_center_empty(self, basic_world):
        """Weapon should damage ring bin 0 when center mass is empty."""
        weapon = WeaponComponent(name="test_melee", range=4.0, damage_per_second=50.0)
        basic_world.add_component(weapon)
        system = MeleeWeaponSystem()
        grid = basic_world.get_singleton(TPGDGrid)
        grid.center_mass = 0.0
        grid.cells[:, 0] = 10.0
        system.execute(basic_world, 1.0)
        # ring0_coverage = 0.5, targetable per track = 5.0, total = 60
        # Each track gets 50 * (5/60) = 4.167 damage
        # grid.cells[0,0] = 10.0 - 4.167 = 5.833
        expected = 10.0 - 50.0 * (5.0 / 60.0)
        assert grid.cells[0, 0] == pytest.approx(expected, abs=1e-10)

    def test_distributes_damage_per_track(self, basic_world):
        """Track with more mass takes more damage."""
        weapon = WeaponComponent(name="test_melee", range=4.0, damage_per_second=100.0)
        basic_world.add_component(weapon)
        system = MeleeWeaponSystem()
        grid = basic_world.get_singleton(TPGDGrid)
        grid.center_mass = 0.0
        grid.cells.fill(0.0)
        grid.cells[0, 0] = 100.0  # Only track 0
        system.execute(basic_world, 1.0)
        assert grid.cells[0, 0] == pytest.approx(50.0)
        assert grid.cells[1, 0] == pytest.approx(0.0)

    def test_no_damage_when_no_mass_in_range(self, basic_world):
        """No damage when no mass in range."""
        weapon = WeaponComponent(name="test_melee", range=4.0, damage_per_second=50.0)
        basic_world.add_component(weapon)
        system = MeleeWeaponSystem()
        grid = basic_world.get_singleton(TPGDGrid)
        grid.center_mass = 0.0
        grid.cells[:, :] = 0.0
        system.execute(basic_world, 1.0)
        assert grid.center_mass == pytest.approx(0.0)
        assert grid.cells[:, 0].sum() == pytest.approx(0.0)

    def test_damage_scales_with_dt(self, basic_world):
        """Damage scales with dt."""
        weapon = WeaponComponent(name="test_melee", range=4.0, damage_per_second=50.0)
        basic_world.add_component(weapon)
        system = MeleeWeaponSystem()
        grid = basic_world.get_singleton(TPGDGrid)
        grid.center_mass = 100.0
        system.execute(basic_world, 0.5)
        assert grid.center_mass == pytest.approx(75.0)

    def test_no_weapon_no_effect(self, basic_world):
        """Without a WeaponComponent, the system does nothing."""
        system = MeleeWeaponSystem()
        grid = basic_world.get_singleton(TPGDGrid)
        grid.center_mass = 100.0
        system.execute(basic_world, 1.0)
        assert grid.center_mass == pytest.approx(100.0)

    def test_center_mass_absorbed_first_then_ring0(self, basic_world):
        """Center mass damaged first before ring bin 0."""
        weapon = WeaponComponent(name="test_melee", range=4.0, damage_per_second=30.0)
        basic_world.add_component(weapon)
        system = MeleeWeaponSystem()
        grid = basic_world.get_singleton(TPGDGrid)
        grid.center_mass = 20.0
        grid.cells[:, 0] = 10.0
        system.execute(basic_world, 1.0)
        # Center share per track = 20/12 = 1.667
        # ring0 targetable per track = 10.0 * 0.5 = 5.0
        # total targetable = 12 * (1.667 + 5.0) = 80
        # Each track gets 30 * (6.667/80) = 2.5 damage
        # 1.667 from center, 0.833 from ring → center_mass = 0
        assert grid.center_mass == pytest.approx(0.0)
        # Each track: 2.5 damage, 1.667 from center, 0.833 from ring0
        # grid.cells[0,0] = 10.0 - 0.833 = 9.167
        assert grid.cells[0, 0] == pytest.approx(10.0 - (30.0 / 12.0 - 20.0 / 12.0), abs=1e-10)

    def test_multiple_weapons_stack_damage(self, basic_world):
        """Multiple WeaponComponents each apply damage."""
        weapon1 = WeaponComponent(name="sword", range=4.0, damage_per_second=30.0)
        weapon2 = WeaponComponent(name="dagger", range=4.0, damage_per_second=20.0)
        basic_world.add_component(weapon1)
        basic_world.add_component(weapon2)
        system = MeleeWeaponSystem()
        grid = basic_world.get_singleton(TPGDGrid)
        grid.center_mass = 100.0
        system.execute(basic_world, 1.0)
        assert grid.center_mass == pytest.approx(50.0)

    def test_range_affects_bin_coverage(self, basic_world):
        """Longer range hits deeper bins."""
        weapon = WeaponComponent(name="long", range=12.0, damage_per_second=100.0)
        basic_world.add_component(weapon)
        system = MeleeWeaponSystem()
        grid = basic_world.get_singleton(TPGDGrid)
        grid.center_mass = 0.0
        grid.cells.fill(0.0)
        grid.cells[0, 2] = 50.0  # Ring bin 2 (radius 10-14m)
        system.execute(basic_world, 1.0)
        # ring bin 2: inner=10.0, coverage = min(1.0, (12-10)/4) = 0.5
        # targetable = 25, track 0 gets 100 * (25/25) = 100, dmg = min(100, 25) = 25
        assert grid.cells[0, 2] == pytest.approx(25.0)

    def test_arc_limits_tracks(self, basic_world):
        """arc_degrees=90 only hits 3 adjacent tracks."""
        weapon = WeaponComponent(name="cone", range=4.0, damage_per_second=100.0, arc_degrees=90.0)
        basic_world.add_component(weapon)
        system = MeleeWeaponSystem()
        grid = basic_world.get_singleton(TPGDGrid)
        grid.center_mass = 0.0
        grid.cells.fill(0.0)
        grid.cells[0, 0] = 100.0  # Track 0
        grid.cells[5, 0] = 100.0  # Track 5 (outside 90° arc from track 0)
        system.execute(basic_world, 1.0)
        # Track 0 should be hit (inside 90° arc centered on track 0)
        assert grid.cells[0, 0] < 100.0
        # Track 5 should NOT be hit (outside 90° arc)
        assert grid.cells[5, 0] == pytest.approx(100.0)


class TestAIFleeSystem:
    """Tests for AIFleeSystem — dummy AI that flees from closest enemy."""

    def test_flees_away_from_mass(self, basic_world):
        """Player should flee away from the track with most mass."""
        system = AIFleeSystem()
        player = basic_world.get_singleton(PlayerComponent)
        player.flee_speed = 5.0

        grid = basic_world.get_singleton(TPGDGrid)
        # Put all mass in track 0 (angle = 15° = positive x-axis)
        grid.cells[0, :] = 100.0

        system.execute(basic_world, 1.0)

        # Track 0 angle = (0 + 0.5) * 30° = 15° → flee angle = 15° + 180° = 195°
        # Velocity should be 5.0 m/s at 195°
        expected_angle = (0.5 * 2 * np.pi / 12) + np.pi  # 15° + 180° = 195°
        expected_vx = 5.0 * np.cos(expected_angle)
        expected_vy = 5.0 * np.sin(expected_angle)
        assert player.velocity.x == pytest.approx(expected_vx, abs=1e-10)
        assert player.velocity.y == pytest.approx(expected_vy, abs=1e-10)

    def test_flees_from_heaviest_track(self, basic_world):
        """Should flee from the track with the most mass when multiple have mass."""
        system = AIFleeSystem()
        player = basic_world.get_singleton(PlayerComponent)
        player.flee_speed = 5.0

        grid = basic_world.get_singleton(TPGDGrid)
        # Put a little mass in track 0, a lot in track 3
        grid.cells[0, :] = 10.0
        grid.cells[3, :] = 100.0

        system.execute(basic_world, 1.0)

        # Track 3 angle = (3 + 0.5) * 30° = 105° → flee angle = 105° + 180° = 285°
        expected_angle = (3.5 * 2 * np.pi / 12) + np.pi
        expected_vx = 5.0 * np.cos(expected_angle)
        expected_vy = 5.0 * np.sin(expected_angle)
        assert player.velocity.x == pytest.approx(expected_vx, abs=1e-10)
        assert player.velocity.y == pytest.approx(expected_vy, abs=1e-10)

    def test_zero_velocity_when_no_mass(self, basic_world):
        """Player velocity should be zero when there's no enemy mass."""
        system = AIFleeSystem()
        player = basic_world.get_singleton(PlayerComponent)
        player.flee_speed = 5.0

        grid = basic_world.get_singleton(TPGDGrid)
        grid.cells[:, :] = 0.0
        grid.center_mass = 0.0

        system.execute(basic_world, 1.0)

        assert player.velocity == Vector2(0.0, 0.0)

    def test_center_mass_distributes_evenly(self, basic_world):
        """Center mass should be distributed evenly across all tracks."""
        system = AIFleeSystem()
        player = basic_world.get_singleton(PlayerComponent)
        player.flee_speed = 5.0

        grid = basic_world.get_singleton(TPGDGrid)
        grid.cells[:, :] = 0.0
        grid.center_mass = 120.0  # 10 per track when distributed

        system.execute(basic_world, 1.0)

        # All tracks have equal mass (10 each), so no dominant direction
        # Velocity should be zero
        assert player.velocity == Vector2(0.0, 0.0)

    def test_flees_from_multi_archetype_mass(self, basic_world):
        """Should consider mass from all enemy archetypes combined."""
        system = AIFleeSystem()
        player = basic_world.get_singleton(PlayerComponent)
        player.flee_speed = 5.0

        # Add a second grid
        archetype2 = EnemyArchetype(
            name="bat", max_hp=20.0, speed=3.0, contact_damage=5.0, inflow_rate=5.0
        )
        grid2 = TPGDGrid(archetype=archetype2)
        basic_world.add_component(grid2)

        grid1 = basic_world.get_singleton(TPGDGrid)
        grid1.cells[:, :] = 0.0
        grid2.cells[:, :] = 0.0

        # Grid 1 has mass in track 0, grid 2 has mass in track 0
        grid1.cells[0, :] = 50.0
        grid2.cells[0, :] = 50.0

        system.execute(basic_world, 1.0)

        # Combined mass in track 0 = 100 → flee angle = 15° + 180° = 195°
        expected_angle = (0.5 * 2 * np.pi / 12) + np.pi
        expected_vx = 5.0 * np.cos(expected_angle)
        expected_vy = 5.0 * np.sin(expected_angle)
        assert player.velocity.x == pytest.approx(expected_vx, abs=1e-10)
        assert player.velocity.y == pytest.approx(expected_vy, abs=1e-10)

    def test_respects_flee_speed(self, basic_world):
        """Player velocity magnitude should equal flee_speed."""
        system = AIFleeSystem()
        player = basic_world.get_singleton(PlayerComponent)
        player.flee_speed = 3.0

        grid = basic_world.get_singleton(TPGDGrid)
        grid.cells[0, :] = 100.0

        system.execute(basic_world, 1.0)

        assert player.velocity.length() == pytest.approx(3.0)


@pytest.fixture
def ranged_archetype():
    return EnemyArchetype(
        name="ranger",
        max_hp=20.0,
        speed=2.0,
        contact_damage=5.0,
        inflow_rate=10.0,
        ranged_damage=8.0,
        ranged_range_bins=3,
    )


@pytest.fixture
def ranged_world(ranged_archetype):
    world = SimulationWorld()
    world.add_component(PlayerComponent())
    world.add_component(TPGDGrid(archetype=ranged_archetype))
    return world


class TestContactDamageSystem:
    """Tests for ContactDamageSystem — contact damage from center mass."""

    def test_contact_damage_applied(self, basic_world):
        """Contact damage should reduce player HP when center_mass > 0."""
        player = basic_world.get_singleton(PlayerComponent)
        grid = basic_world.get_singleton(TPGDGrid)
        grid.center_mass = 50.0  # Mass in center

        system = ContactDamageSystem()
        system.execute(basic_world, 1.0)

        # contact_damage = 5.0, dt = 1.0 → 5 damage
        assert player.hp == pytest.approx(95.0)

    def test_no_contact_damage_when_no_mass(self, basic_world):
        """No damage when center_mass is zero."""
        player = basic_world.get_singleton(PlayerComponent)
        grid = basic_world.get_singleton(TPGDGrid)
        grid.center_mass = 0.0

        system = ContactDamageSystem()
        system.execute(basic_world, 1.0)

        assert player.hp == pytest.approx(100.0)

    def test_contact_damage_scales_with_dt(self, basic_world):
        """Double dt should double damage."""
        player = basic_world.get_singleton(PlayerComponent)
        grid = basic_world.get_singleton(TPGDGrid)
        grid.center_mass = 50.0

        system = ContactDamageSystem()
        system.execute(basic_world, 2.0)

        # contact_damage = 5.0, dt = 2.0 → 10 damage
        assert player.hp == pytest.approx(90.0)

    def test_contact_damage_per_archetype(self, basic_world, zombie_archetype):
        """Multiple grids with center mass should stack damage."""
        player = basic_world.get_singleton(PlayerComponent)
        grid1 = basic_world.get_singleton(TPGDGrid)
        grid1.center_mass = 50.0

        # Add a second grid with a different archetype
        grid2 = TPGDGrid(archetype=zombie_archetype)
        grid2.center_mass = 30.0
        basic_world.add_component(grid2)

        system = ContactDamageSystem()
        system.execute(basic_world, 1.0)

        # Both have contact_damage=5.0, dt=1.0 → 10 total damage
        assert player.hp == pytest.approx(90.0)

    def test_no_damage_when_player_dead(self, basic_world):
        """No contact damage applied when player is already dead."""
        player = basic_world.get_singleton(PlayerComponent)
        player.hp = 0.0
        grid = basic_world.get_singleton(TPGDGrid)
        grid.center_mass = 50.0

        system = ContactDamageSystem()
        system.execute(basic_world, 1.0)

        assert player.hp == pytest.approx(0.0)

    def test_no_damage_when_contact_damage_zero(self, basic_world):
        """No damage when archetype has contact_damage=0."""
        arch = EnemyArchetype(
            name="harmless", max_hp=10.0, speed=0.0,
            contact_damage=0.0, inflow_rate=0.0,
        )
        world = SimulationWorld()
        world.add_component(PlayerComponent())
        world.add_component(TPGDGrid(archetype=arch))
        player = world.get_singleton(PlayerComponent)
        grid = world.get_singleton(TPGDGrid)
        grid.center_mass = 50.0

        system = ContactDamageSystem()
        system.execute(world, 1.0)

        assert player.hp == pytest.approx(100.0)


class TestRangedDamageSystem:
    """Tests for RangedDamageSystem — ranged damage from outer bins."""

    def test_ranged_damage_applied(self, ranged_world):
        """Ranged damage should reduce player HP when mass is in ranged bins."""
        player = ranged_world.get_singleton(PlayerComponent)
        grid = ranged_world.get_singleton(TPGDGrid)
        # Put mass in bin 0 (first ring bin, 2-6m) — within ranged_range_bins=3
        grid.cells[0, 0] = 20.0  # Exactly 1 enemy's worth of HP

        system = RangedDamageSystem()
        system.execute(ranged_world, 1.0)

        # ranged_damage=8.0, mass_fraction=1.0, dt=1.0 → 8 damage
        assert player.hp == pytest.approx(92.0)

    def test_no_ranged_damage_when_no_mass(self, ranged_world):
        """No damage when no mass in ranged bins."""
        player = ranged_world.get_singleton(PlayerComponent)

        system = RangedDamageSystem()
        system.execute(ranged_world, 1.0)

        assert player.hp == pytest.approx(100.0)

    def test_ranged_damage_scales_with_mass_fraction(self, ranged_world):
        """Less mass should scale damage down proportionally."""
        player = ranged_world.get_singleton(PlayerComponent)
        grid = ranged_world.get_singleton(TPGDGrid)
        # Half an enemy's worth of HP
        grid.cells[0, 0] = 10.0  # max_hp=20.0, so mass_fraction=0.5

        system = RangedDamageSystem()
        system.execute(ranged_world, 1.0)

        # ranged_damage=8.0, mass_fraction=0.5, dt=1.0 → 4 damage
        assert player.hp == pytest.approx(96.0)

    def test_ranged_damage_scales_with_dt(self, ranged_world):
        """Double dt should double damage."""
        player = ranged_world.get_singleton(PlayerComponent)
        grid = ranged_world.get_singleton(TPGDGrid)
        grid.cells[0, 0] = 20.0

        system = RangedDamageSystem()
        system.execute(ranged_world, 2.0)

        # ranged_damage=8.0, mass_fraction=1.0, dt=2.0 → 16 damage
        assert player.hp == pytest.approx(84.0)

    def test_ranged_damage_zero_for_melee_archetype(self, basic_world):
        """Melee archetype with ranged_damage=0 should deal no ranged damage."""
        player = basic_world.get_singleton(PlayerComponent)
        grid = basic_world.get_singleton(TPGDGrid)
        grid.cells[0, 0] = 50.0

        system = RangedDamageSystem()
        system.execute(basic_world, 1.0)

        # zombie has ranged_damage=0 → no damage
        assert player.hp == pytest.approx(100.0)

    def test_ranged_damage_from_multiple_tracks(self, ranged_world):
        """Mass in multiple tracks should still deal full damage."""
        player = ranged_world.get_singleton(PlayerComponent)
        grid = ranged_world.get_singleton(TPGDGrid)
        # Spread mass across tracks — still 1 enemy's worth total
        grid.cells[0, 0] = 10.0
        grid.cells[1, 0] = 10.0

        system = RangedDamageSystem()
        system.execute(ranged_world, 1.0)

        # mass_in_range=20.0, max_hp=20.0 → mass_fraction=1.0 → 8 damage
        assert player.hp == pytest.approx(92.0)

    def test_no_damage_when_player_dead(self, ranged_world):
        """No ranged damage when player is already dead."""
        player = ranged_world.get_singleton(PlayerComponent)
        player.hp = 0.0
        grid = ranged_world.get_singleton(TPGDGrid)
        grid.cells[0, 0] = 20.0

        system = RangedDamageSystem()
        system.execute(ranged_world, 1.0)

        assert player.hp == pytest.approx(0.0)


class TestInflowSuppression:
    """Tests for InflowSystem per-track suppression for ranged archetypes."""

    def test_inflow_suppressed_when_mass_in_range(self, ranged_world):
        """Track with mass in ranged bins should not receive inflow."""
        grid = ranged_world.get_singleton(TPGDGrid)
        grid.cells.fill(0.0)
        # Put mass in track 0, bin 0 (within ranged_range_bins=3)
        grid.cells[0, 0] = 10.0

        system = InflowSystem()
        system.execute(ranged_world, 1.0)

        # Track 0 should NOT have received inflow
        # Other tracks should have received inflow_rate * dt / num_tracks
        expected_per_track = 10.0 / 12  # inflow_rate=10.0, dt=1.0, 12 tracks
        assert grid.cells[0, -1] == pytest.approx(0.0)  # Suppressed
        assert grid.cells[1, -1] == pytest.approx(expected_per_track)

    def test_inflow_normal_for_empty_tracks(self, ranged_world):
        """Tracks without mass in range should receive inflow normally."""
        grid = ranged_world.get_singleton(TPGDGrid)
        grid.cells.fill(0.0)

        system = InflowSystem()
        system.execute(ranged_world, 1.0)

        # All tracks should receive inflow (no mass anywhere)
        expected_per_track = 10.0 / 12
        for t in range(12):
            assert grid.cells[t, -1] == pytest.approx(expected_per_track)

    def test_inflow_suppression_partial_tracks(self, ranged_world):
        """Only tracks with mass in range should be suppressed."""
        grid = ranged_world.get_singleton(TPGDGrid)
        grid.cells.fill(0.0)
        # Put mass in tracks 0 and 5
        grid.cells[0, 1] = 5.0  # Bin 1 is within ranged_range_bins=3
        grid.cells[5, 2] = 8.0  # Bin 2 is within ranged_range_bins=3

        system = InflowSystem()
        system.execute(ranged_world, 1.0)

        expected_per_track = 10.0 / 12
        # Tracks 0 and 5 should be suppressed
        assert grid.cells[0, -1] == pytest.approx(0.0)
        assert grid.cells[5, -1] == pytest.approx(0.0)
        # Track 1 should receive inflow
        assert grid.cells[1, -1] == pytest.approx(expected_per_track)

    def test_inflow_suppression_melee_archetype(self, basic_world):
        """Melee archetype (ranged_damage=0) should not suppress inflow."""
        grid = basic_world.get_singleton(TPGDGrid)
        grid.cells.fill(0.0)
        grid.cells[0, 0] = 50.0  # Mass in bin 0

        system = InflowSystem()
        system.execute(basic_world, 1.0)

        # zombie has ranged_damage=0 → no suppression → all tracks get inflow
        expected_per_track = 10.0 / 12
        assert grid.cells[0, -1] == pytest.approx(expected_per_track)
        assert grid.cells[1, -1] == pytest.approx(expected_per_track)


class TestSpawnerSystem:
    """Tests for SpawnerSystem — range maintenance + spawning."""

    @pytest.fixture
    def spawner_world(self):
        """World with two grids: source (spawner) and target (zombie)."""
        world = SimulationWorld()
        source_grid = TPGDGrid(
            archetype=EnemyArchetype(
                name="spawner", max_hp=50, speed=0.5,
                contact_damage=0, inflow_rate=5.0,
            ),
        )
        target_grid = TPGDGrid(
            archetype=EnemyArchetype(
                name="zombie", max_hp=10, speed=1.0,
                contact_damage=5, inflow_rate=10.0,
            ),
        )
        world.add_component(source_grid)
        world.add_component(target_grid)
        world.add_component(SpawnerComponent(
            source_grid=source_grid,
            target_grid=target_grid,
            spawn_rate=5.0,
            hold_bin=2,
        ))
        return world

    def test_maintains_range(self, spawner_world):
        """Mass in inner bins (0, 1) gets pushed to hold_bin."""
        source = spawner_world.get_singleton(SpawnerComponent).source_grid
        source.cells.fill(0.0)
        source.cells[0, 0] = 10.0  # Bin 0 → should move to bin 2
        source.cells[3, 1] = 5.0   # Bin 1 → should move to bin 2

        system = SpawnerSystem()
        system.execute(spawner_world, 1.0)

        assert source.cells[0, 0] == pytest.approx(0.0)
        assert source.cells[0, 2] == pytest.approx(10.0)
        assert source.cells[3, 1] == pytest.approx(0.0)
        assert source.cells[3, 2] == pytest.approx(5.0)

    def test_pulls_back_outward_mass(self, spawner_world):
        """Mass in outer bins (3) gets pulled back to hold_bin."""
        source = spawner_world.get_singleton(SpawnerComponent).source_grid
        source.cells.fill(0.0)
        source.cells[2, 3] = 7.0  # Bin 3 → should move to bin 2
        source.cells[5, 3] = 3.0  # Bin 3 → should move to bin 2

        system = SpawnerSystem()
        system.execute(spawner_world, 1.0)

        assert source.cells[2, 3] == pytest.approx(0.0)
        assert source.cells[2, 2] == pytest.approx(7.0)
        assert source.cells[5, 3] == pytest.approx(0.0)
        assert source.cells[5, 2] == pytest.approx(3.0)

    def test_spawns_mass_to_target(self, spawner_world):
        """Spawner adds mass to the target grid's outermost bin."""
        spawner = spawner_world.get_singleton(SpawnerComponent)
        target = spawner.target_grid
        target.cells.fill(0.0)

        system = SpawnerSystem()
        system.execute(spawner_world, 1.0)

        # spawn_rate=5.0, dt=1.0 → 5.0 total mass / 12 tracks
        expected_per_track = 5.0 / 12
        for t in range(target.num_tracks):
            assert target.cells[t, -1] == pytest.approx(expected_per_track)

    def test_spawn_scales_with_dt(self, spawner_world):
        """Double dt → double spawn mass."""
        spawner = spawner_world.get_singleton(SpawnerComponent)
        target = spawner.target_grid
        target.cells.fill(0.0)

        system = SpawnerSystem()
        system.execute(spawner_world, 2.0)

        expected_per_track = 10.0 / 12  # 5.0 * 2.0 / 12
        for t in range(target.num_tracks):
            assert target.cells[t, -1] == pytest.approx(expected_per_track)

    def test_no_spawn_when_no_target(self):
        """Spawner with no target grid should not crash and not spawn."""
        world = SimulationWorld()
        source = TPGDGrid(
            archetype=EnemyArchetype(
                name="spawner", max_hp=50, speed=0.5,
                contact_damage=0, inflow_rate=5.0,
            ),
        )
        world.add_component(source)
        world.add_component(SpawnerComponent(
            source_grid=source,
            target_grid=None,
            spawn_rate=5.0,
            hold_bin=1,
        ))

        system = SpawnerSystem()
        # Should not raise
        system.execute(world, 1.0)

    def test_spawner_does_not_contact_damage(self, spawner_world):
        """Spawner archetype has contact_damage=0 → no contact damage."""
        spawner = spawner_world.get_singleton(SpawnerComponent)
        source = spawner.source_grid
        player = PlayerComponent()
        spawner_world.add_component(player)
        source.cells.fill(0.0)
        source.cells[0, 0] = 100.0  # Mass in center

        system = ContactDamageSystem()
        system.execute(spawner_world, 1.0)

        # spawner archetype has contact_damage=0 → no damage
        assert player.hp == pytest.approx(100.0)

    def test_range_maintained_after_advance(self, spawner_world):
        """After EnemyAdvanceSystem moves mass inward, SpawnerSystem corrects it."""
        spawner = spawner_world.get_singleton(SpawnerComponent)
        source = spawner.source_grid
        source.cells.fill(0.0)
        source.cells[3, 3] = 10.0  # Mass in bin 3

        # First advance (speed=0.5, dt=1.0 → moves mass from bin 3 to bin 2)
        advance = EnemyAdvanceSystem()
        advance.execute(spawner_world, 1.0)

        # After advance, mass should be in bin 2 (which is hold_bin)
        # But if speed pushed it further, spawner should correct
        spawner_sys = SpawnerSystem()
        spawner_sys.execute(spawner_world, 1.0)

        # Mass should be in hold_bin (bin 2)
        assert source.cells[3, 2] == pytest.approx(10.0)
        assert source.cells[3, 3] == pytest.approx(0.0)


class TestRangedWeaponSystem:
    """Tests for RangedWeaponSystem — single-target precision weapon."""

    def test_hits_center_mass(self, basic_world):
        """Center mass is closest, should be hit first."""
        weapon = RangedWeaponComponent(name="rifle", range=20.0, damage_per_second=50.0)
        basic_world.add_component(weapon)
        system = RangedWeaponSystem()
        grid = basic_world.get_singleton(TPGDGrid)
        grid.center_mass = 100.0
        system.execute(basic_world, 1.0)
        assert grid.center_mass == pytest.approx(50.0)

    def test_hits_ring_bin0_when_center_empty(self, basic_world):
        """No center mass, hits ring bin 0."""
        weapon = RangedWeaponComponent(name="rifle", range=20.0, damage_per_second=50.0)
        basic_world.add_component(weapon)
        system = RangedWeaponSystem()
        grid = basic_world.get_singleton(TPGDGrid)
        grid.center_mass = 0.0
        grid.cells[0, 0] = 100.0  # Track 0, ring bin 0
        system.execute(basic_world, 1.0)
        assert grid.cells[0, 0] == pytest.approx(50.0)

    def test_hits_closest_track(self, basic_world):
        """Multiple tracks with mass, hits the first one found (track 0)."""
        weapon = RangedWeaponComponent(name="rifle", range=20.0, damage_per_second=100.0)
        basic_world.add_component(weapon)
        system = RangedWeaponSystem()
        grid = basic_world.get_singleton(TPGDGrid)
        grid.center_mass = 0.0
        grid.cells.fill(0.0)
        grid.cells[0, 0] = 50.0   # Track 0
        grid.cells[5, 0] = 100.0  # Track 5 (further in search order)
        system.execute(basic_world, 1.0)
        # Track 0 is found first (b=0, t=0), all damage goes there
        assert grid.cells[0, 0] == pytest.approx(0.0)  # All 100 damage
        assert grid.cells[5, 0] == pytest.approx(100.0)  # Untouched

    def test_no_damage_when_out_of_range(self, basic_world):
        """Mass exists but beyond weapon range."""
        weapon = RangedWeaponComponent(name="rifle", range=2.0, damage_per_second=50.0)
        basic_world.add_component(weapon)
        system = RangedWeaponSystem()
        grid = basic_world.get_singleton(TPGDGrid)
        grid.center_mass = 0.0
        grid.cells[0, 2] = 100.0  # Ring bin 2 (radius 10-14m), beyond range=2
        system.execute(basic_world, 1.0)
        assert grid.cells[0, 2] == pytest.approx(100.0)

    def test_damage_scales_with_dt(self, basic_world):
        """Damage scales linearly with dt."""
        weapon = RangedWeaponComponent(name="rifle", range=20.0, damage_per_second=50.0)
        basic_world.add_component(weapon)
        system = RangedWeaponSystem()
        grid = basic_world.get_singleton(TPGDGrid)
        grid.center_mass = 100.0
        system.execute(basic_world, 0.5)
        assert grid.center_mass == pytest.approx(75.0)

    def test_no_weapon_no_effect(self, basic_world):
        """Without RangedWeaponComponent, nothing happens."""
        system = RangedWeaponSystem()
        grid = basic_world.get_singleton(TPGDGrid)
        grid.center_mass = 100.0
        system.execute(basic_world, 1.0)
        assert grid.center_mass == pytest.approx(100.0)

    def test_multiple_weapons_stack(self, basic_world):
        """Multiple RangedWeaponComponents each fire independently."""
        weapon1 = RangedWeaponComponent(name="rifle", range=20.0, damage_per_second=30.0)
        weapon2 = RangedWeaponComponent(name="pistol", range=20.0, damage_per_second=20.0)
        basic_world.add_component(weapon1)
        basic_world.add_component(weapon2)
        system = RangedWeaponSystem()
        grid = basic_world.get_singleton(TPGDGrid)
        grid.center_mass = 100.0
        system.execute(basic_world, 1.0)
        assert grid.center_mass == pytest.approx(50.0)

    def test_range_affects_bin_reach(self, basic_world):
        """Longer range can hit deeper bins."""
        weapon = RangedWeaponComponent(name="sniper", range=12.0, damage_per_second=100.0)
        basic_world.add_component(weapon)
        system = RangedWeaponSystem()
        grid = basic_world.get_singleton(TPGDGrid)
        grid.center_mass = 0.0
        grid.cells.fill(0.0)
        grid.cells[0, 2] = 50.0  # Ring bin 2 (radius 10-14m), range=12 covers it
        system.execute(basic_world, 1.0)
        assert grid.cells[0, 2] == pytest.approx(0.0)  # All 100 damage

    def test_prefers_center_over_ring(self, basic_world):
        """Center mass present, ring also has mass → center is hit."""
        weapon = RangedWeaponComponent(name="rifle", range=20.0, damage_per_second=50.0)
        basic_world.add_component(weapon)
        system = RangedWeaponSystem()
        grid = basic_world.get_singleton(TPGDGrid)
        grid.center_mass = 30.0
        grid.cells[0, 0] = 100.0
        system.execute(basic_world, 1.0)
        # Center is closer, so all damage goes to center
        assert grid.center_mass == pytest.approx(0.0)  # 30 taken, 20 overflow... wait
        # Actually: dmg = min(50, 30) = 30, center_mass = 0, ring untouched
        assert grid.cells[0, 0] == pytest.approx(100.0)


class TestLevelUpSystem:
    """Tests for LevelUpSystem — XP accumulation and level-up mechanics."""

    @pytest.fixture
    def level_world(self, zombie_archetype):
        """World with LevelComponent, a weapon, and a grid with mass."""
        world = SimulationWorld()
        world.add_component(LevelComponent())
        world.add_component(PlayerComponent(flee_speed=6.0))
        grid = TPGDGrid(archetype=zombie_archetype)
        world.add_component(grid)
        world.add_component(WeaponComponent(name="sword", range=4.0, damage_per_second=50.0))
        return world

    def test_xp_awarded_on_melee_damage(self, level_world):
        """Melee damage awards XP proportional to damage * xp_value."""
        grid = level_world.get_singleton(TPGDGrid)
        grid.center_mass = 100.0
        system = MeleeWeaponSystem()
        system.execute(level_world, 1.0)
        level = level_world.get_singleton(LevelComponent)
        # 50 damage * 1.0 xp_value * 1.0 distance_mult = 50 XP
        assert level.xp == pytest.approx(50.0, abs=1e-9)

    def test_xp_awarded_on_ranged_damage(self, level_world):
        """Ranged weapon damage awards XP."""
        level_world.add_component(RangedWeaponComponent(name="rifle", range=20.0, damage_per_second=30.0))
        grid = level_world.get_singleton(TPGDGrid)
        grid.center_mass = 100.0
        system = RangedWeaponSystem()
        system.execute(level_world, 1.0)
        level = level_world.get_singleton(LevelComponent)
        # 30 damage * 1.0 xp_value * 1.0 distance_mult = 30 XP
        assert level.xp == pytest.approx(30.0, abs=1e-9)

    def test_level_up_threshold(self, level_world):
        """Level up when XP >= xp_to_next_level (100 for level 1->2)."""
        level = level_world.get_singleton(LevelComponent)
        level.xp = 100.0  # Exactly enough for level 1->2
        system = LevelUpSystem()
        system.execute(level_world, 1.0)
        assert level.level == 2
        assert level.xp == pytest.approx(0.0)
        assert level.xp_to_next_level == pytest.approx(200.0)  # level 2->3 needs 200

    def test_dps_multiplier_increases(self, level_world):
        """Level-up increases DPS multiplier by 10% per level."""
        level = level_world.get_singleton(LevelComponent)
        level.xp = 300.0  # Enough for level 1->2 (100) + level 2->3 (200)
        system = LevelUpSystem()
        system.execute(level_world, 1.0)
        # After two level-ups: level 3, dps_multiplier = 1.0 + (3-1)*0.10 = 1.20
        assert level.level == 3
        assert level.dps_multiplier == pytest.approx(1.20)
        assert level.xp == pytest.approx(0.0)

    def test_no_level_up_below_threshold(self, level_world):
        """No level-up when XP is below threshold."""
        level = level_world.get_singleton(LevelComponent)
        level.xp = 50.0
        system = LevelUpSystem()
        system.execute(level_world, 1.0)
        assert level.level == 1
        assert level.xp == pytest.approx(50.0)

    def test_no_level_component_no_error(self):
        """LevelUpSystem handles missing LevelComponent gracefully."""
        world = SimulationWorld()
        system = LevelUpSystem()
        # Should not raise
        system.execute(world, 1.0)

    def test_xp_scales_with_damage_amount(self, level_world):
        """More damage = more XP."""
        grid = level_world.get_singleton(TPGDGrid)
        grid.center_mass = 200.0
        system = MeleeWeaponSystem()
        system.execute(level_world, 1.0)
        level = level_world.get_singleton(LevelComponent)
        # 50 damage * 1.0 xp_value * 1.0 distance_mult = 50 XP
        assert level.xp == pytest.approx(50.0, abs=1e-9)

    def test_xp_scales_with_xp_value(self, level_world):
        """Archetypes with higher xp_value give more XP."""
        grid = level_world.get_singleton(TPGDGrid)
        grid.center_mass = 100.0
        # Override archetype xp_value
        grid.archetype = EnemyArchetype(
            name="boss", max_hp=50.0, speed=1.0,
            contact_damage=0.0, inflow_rate=0.0, xp_value=5.0,
        )
        system = MeleeWeaponSystem()
        system.execute(level_world, 1.0)
        level = level_world.get_singleton(LevelComponent)
        # 50 damage * 5.0 xp_value * 1.0 distance_mult = 250 XP
        assert level.xp == pytest.approx(250.0, abs=1e-9)

    def test_distance_multiplier_center(self, level_world):
        """Center mass damage gives 1.0x XP multiplier."""
        grid = level_world.get_singleton(TPGDGrid)
        grid.center_mass = 100.0
        system = MeleeWeaponSystem()
        system.execute(level_world, 1.0)
        level = level_world.get_singleton(LevelComponent)
        # Center: 1.0x multiplier
        assert level.xp == pytest.approx(50.0, abs=1e-9)

    def test_distance_multiplier_ring_bin(self, level_world):
        """Ring bin damage gives reduced XP multiplier."""
        grid = level_world.get_singleton(TPGDGrid)
        grid.center_mass = 0.0  # No center mass, so weapon hits ring bins
        grid.cells[0, 0] = 100.0  # Ring bin 0, track 0
        system = MeleeWeaponSystem()
        system.execute(level_world, 1.0)
        level = level_world.get_singleton(LevelComponent)
        # Ring bin 0: 0.8x multiplier
        # 50 damage * 1.0 xp_value * 0.8 = 40 XP
        assert level.xp == pytest.approx(40.0, abs=1e-9)
