#!/usr/bin/env python3
"""PGDFsim — TPGD Simulation Visualization.

Runs a simple simulation loop with random enemy inflow and AI flee behavior,
rendering each step as a polar heatmap frame, then compiles into a GIF.
"""

from __future__ import annotations

import io
import math
import random
from pathlib import Path

import numpy as np
from matplotlib import pyplot as plt
from PIL import Image

from src.simulation import SimulationWorld
from src.tpgd import (
    AIFleeSystem,
    ContactDamageSystem,
    EnemyAdvanceSystem,
    EnemyArchetype,
    InflowSystem,
    LevelComponent,
    LevelUpSystem,
    MeleeWeaponSystem,
    MovementRemapSystem,
    PlayerComponent,
    PlayerMovementSystem,
    RangedDamageSystem,
    RangedWeaponComponent,
    RangedWeaponSystem,
    SpawnerComponent,
    SpawnerSystem,
    TPGDGrid,
    WeaponComponent,
)

# ---------------------------------------------------------------------------
# Simulation config
# ---------------------------------------------------------------------------
NUM_STEPS = 60
DT = 0.25  # seconds per step
INFLOW_PER_STEP = 15.0  # base HP mass spawned per step (split across archetypes)

# Enemy archetypes
ARCHETYPES = [
    EnemyArchetype(name="zombie", max_hp=10.0, speed=2.0, contact_damage=5.0, inflow_rate=0.0),
    EnemyArchetype(name="bat", max_hp=5.0, speed=4.0, contact_damage=2.0, inflow_rate=0.0),
    EnemyArchetype(name="tank", max_hp=30.0, speed=1.0, contact_damage=15.0, inflow_rate=0.0),
    EnemyArchetype(
        name="ranger", max_hp=20.0, speed=2.0, contact_damage=5.0, inflow_rate=0.0,
        ranged_damage=8.0, ranged_range_bins=3,
    ),
    EnemyArchetype(
        name="spawner", max_hp=20.0, speed=2.5, contact_damage=0.0, inflow_rate=0.0,
    ),
]

# ---------------------------------------------------------------------------
# Build the simulation world
# ---------------------------------------------------------------------------
world = SimulationWorld()

# Player at center
player = PlayerComponent(flee_speed=6.0)
world.add_component(player)

# One grid per archetype
grids: list[TPGDGrid] = []
for arch in ARCHETYPES:
    grid = TPGDGrid(archetype=arch)
    world.add_component(grid)
    grids.append(grid)

# Spawner: spawner grid spawns into zombie grid (grids[0])
spawner_grid = grids[4]  # spawner is the 5th archetype
zombie_grid = grids[0]   # zombie is the 1st archetype
world.add_component(SpawnerComponent(
    source_grid=spawner_grid,
    target_grid=zombie_grid,
    spawn_rate=5.0,
    hold_bin=2,
))

# XP / Level-up tracker
world.add_component(LevelComponent())

# Melee weapon (AoE) — damages all mass within range
world.add_component(WeaponComponent(name="sword", range=4.0, damage_per_second=40.0))

# Ranged precision weapon (single-target) — hits the closest cell
world.add_component(RangedWeaponComponent(name="rifle", range=20.0, damage_per_second=60.0))

# Register systems (execution order matters)
world.add_system(AIFleeSystem())           # 1. AI decides where to flee
world.add_system(PlayerMovementSystem())    # 2. Player moves
world.add_system(MovementRemapSystem())     # 3. Remap grids for player movement
world.add_system(InflowSystem())            # 4. Spawn new enemy mass
world.add_system(EnemyAdvanceSystem())      # 5. Enemy mass drifts inward
world.add_system(SpawnerSystem())           # 6. Spawner maintains range + spawns
world.add_system(MeleeWeaponSystem())       # 7. Melee AoE weapon damages nearby mass
world.add_system(RangedWeaponSystem())      # 8. Ranged precision weapon hits closest cell
world.add_system(ContactDamageSystem())     # 9. Contact damage from center mass
world.add_system(RangedDamageSystem())      # 10. Ranged damage from outer mass
world.add_system(LevelUpSystem())           # 11. Check for level-up after XP is awarded

# ---------------------------------------------------------------------------
# Rendering helpers
# ---------------------------------------------------------------------------
NUM_TRACKS = 12
NUM_RING_BINS = 4
BIN_WIDTH = 4.0
MAX_RANGE = 20.0

# Colors for each archetype (distinct, visible on dark background)
ARCH_COLORS = ["#ff6b6b", "#ffd93d", "#6bcbff", "#69db7c", "#da77f2"]
ARCH_CMAPS = [plt.cm.Reds, plt.cm.YlOrBr, plt.cm.Blues, plt.cm.Greens, plt.cm.Purples]


def _draw_polar_grid(ax: plt.Axes) -> None:
    """Draw radial rings and track lines on a polar axis."""
    track_width = 2 * math.pi / NUM_TRACKS
    for b in range(NUM_RING_BINS + 2):
        r = (b + 0.5) * BIN_WIDTH
        ax.plot(
            np.linspace(0, 2 * math.pi, 100),
            np.full(100, r),
            color="gray", linewidth=0.3, alpha=0.5,
        )
    for t in range(NUM_TRACKS):
        angle = t * track_width
        ax.plot(
            [angle, angle], [0, MAX_RANGE],
            color="gray", linewidth=0.3, alpha=0.3,
        )


def _draw_heatmap(
    ax: plt.Axes,
    cells: np.ndarray,
    center_mass: float,
    cmap,
    max_val: float,
    show_labels: bool,
) -> None:
    """Draw a single polar heatmap on the given axis."""
    track_width = 2 * math.pi / NUM_TRACKS
    normed = cells / max_val if max_val > 0 else cells

    for t in range(NUM_TRACKS):
        theta_start = t * track_width
        for b in range(NUM_RING_BINS):
            r_inner = (b + 0.5) * BIN_WIDTH
            val = normed[t, b]
            color = cmap(val) if val > 0 else (0.05, 0.05, 0.05, 1.0)
            ax.bar(
                theta_start, BIN_WIDTH, bottom=r_inner,
                width=track_width, color=color,
                edgecolor="gray", linewidth=0.3, align="edge",
            )

    # Center circle
    center_norm = center_mass / max_val if max_val > 0 else 0
    center_color = cmap(center_norm) if center_norm > 0 else (0.05, 0.05, 0.05, 1.0)
    center_r = BIN_WIDTH / 2.0
    theta_grid = np.linspace(0, 2 * math.pi, 50)
    ax.fill(
        theta_grid, np.full_like(theta_grid, center_r),
        color=center_color, edgecolor="gray", linewidth=0.5,
    )

    # Cell value labels
    if show_labels:
        for t in range(NUM_TRACKS):
            theta_mid = (t + 0.5) * track_width
            for b in range(NUM_RING_BINS):
                val = cells[t, b]
                if val > 0.5:
                    r_center = (b + 1.0) * BIN_WIDTH
                    ax.annotate(
                        f"{val:.0f}",
                        xy=(theta_mid, r_center),
                        fontsize=6, color="white",
                        ha="center", va="center",
                        alpha=0.95, fontweight="bold",
                    )
        if center_mass > 0.5:
            ax.annotate(
                f"{center_mass:.0f}",
                xy=(0, 0), fontsize=7, color="white",
                ha="center", va="center",
                alpha=0.95, fontweight="bold",
            )

    ax.set_ylim(0, MAX_RANGE + 2)
    ax.set_xticks([])
    ax.set_yticks([])


def render_frame(
    step: int,
    player: PlayerComponent,
    grids: list[TPGDGrid],
) -> plt.Figure:
    """Render a grid of polar heatmaps: combined + one per archetype.

    Uses 2×3 layout for 5 archetypes (6 panels total).
    """
    n_grids = len(grids)
    # Determine layout: 2×3 for 5 archetypes, 2×2 for 3, etc.
    n_cols = 3 if n_grids >= 4 else 2
    n_rows = (n_grids + n_cols) // n_cols
    fig, axes = plt.subplots(
        n_rows, n_cols, figsize=(6 * n_cols, 6 * n_rows),
        subplot_kw={"projection": "polar"},
    )
    all_axes = axes.flatten()

    # Hide unused axes
    for ax in all_axes[n_grids + 1:]:
        ax.set_visible(False)

    # Configure all polar axes
    for ax in all_axes:
        ax.set_theta_zero_location("E")
        ax.set_theta_direction(-1)
        ax.set_theta_offset(-math.pi / NUM_TRACKS)

    # Compute per-archetype max for independent color scaling
    per_arch_max = []
    for grid in grids:
        m = max(grid.cells.max(), grid.center_mass, 1.0)
        per_arch_max.append(m)

    # Combined max
    combined_cells = sum(grid.cells for grid in grids)
    combined_center = sum(grid.center_mass for grid in grids)
    combined_max = max(combined_cells.max(), combined_center, 1.0)

    track_width = 2 * math.pi / NUM_TRACKS

    # --- Panel 0: Combined (all archetypes summed) ---
    ax0 = all_axes[0]
    _draw_polar_grid(ax0)
    _draw_heatmap(ax0, combined_cells, combined_center, plt.cm.hot, combined_max, show_labels=True)
    ax0.set_title("Combined", fontsize=11, fontweight="bold", pad=12)

    # Player direction arrow on combined panel
    if player.velocity.length() > 0.1:
        arrow_angle = math.atan2(player.velocity.y, player.velocity.x)
        ax0.annotate(
            "", xy=(arrow_angle, 3.0), xytext=(arrow_angle, 0.0),
            arrowprops=dict(arrowstyle="->", color="cyan", lw=2.5, shrinkA=0, shrinkB=0),
        )
        ax0.annotate(
            f"v={player.velocity.length():.1f} m/s",
            xy=(arrow_angle, 4.2), fontsize=7, color="cyan",
            ha="center", va="center",
        )

    # --- Panels 1..N: One per archetype ---
    for i, (grid, ax) in enumerate(zip(grids, all_axes[1:])):
        _draw_polar_grid(ax)
        _draw_heatmap(
            ax, grid.cells, grid.center_mass,
            ARCH_CMAPS[i], per_arch_max[i],
            show_labels=True,
        )
        total = grid.total_mass
        ax.set_title(
            f"{grid.archetype.name}  ({total:.0f} HP)",
            fontsize=11, fontweight="bold", pad=12, color=ARCH_COLORS[i],
        )

    # --- Global title ---
    fig.suptitle(
        f"Step {step}  |  "
        f"Player pos=({player.position.x:.1f}, {player.position.y:.1f})  |  "
        f"HP={player.hp:.0f}",
        fontsize=12, y=0.98,
    )

    fig.tight_layout(rect=[0, 0, 1, 0.95])
    return fig


# ---------------------------------------------------------------------------
# Simulation loop
# ---------------------------------------------------------------------------
print("Running simulation...")
pil_images: list[Image.Image] = []

for step in range(NUM_STEPS):
    # --- Random inflow: spawn enemy mass in random directions ---
    for grid in grids:
        inflow_amt = INFLOW_PER_STEP / len(grids) * random.uniform(0.5, 1.5)
        mass_per_track = inflow_amt / NUM_TRACKS
        num_active = random.randint(1, 4)
        active_tracks = random.sample(range(NUM_TRACKS), num_active)
        for t in active_tracks:
            grid.cells[t, -1] += mass_per_track * (NUM_TRACKS / num_active)

    # --- Step the simulation ---
    world.step(DT)

    # --- Render frame → immediately convert to PIL image and close ---
    fig = render_frame(step, player, grids)
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=100, bbox_inches="tight")
    plt.close(fig)
    buf.seek(0)
    pil_images.append(Image.open(buf).convert("RGBA"))

    if (step + 1) % 10 == 0:
        print(f"  Step {step + 1}/{NUM_STEPS}")

# ---------------------------------------------------------------------------
# Compile GIF
# ---------------------------------------------------------------------------
print("Compiling GIF...")
gif_path = Path("simulation.gif")

# Save as GIF
pil_images[0].save(
    gif_path,
    save_all=True,
    append_images=pil_images[1:],
    duration=DT * 1000,  # ms per frame
    loop=0,
    optimize=False,
)

print(f"Done! GIF saved to {gif_path}")
print(f"  {NUM_STEPS} frames, {DT * 1000:.0f}ms per frame")
