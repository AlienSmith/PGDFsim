from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any

from .component import Component
from .system import System


@dataclass
class SimulationWorld:
    """The simulation orchestrator.

    Holds components in typed lists and runs systems in registration order.

    Components are stored as:
        {ComponentType: [instance1, instance2, ...]}

    Systems are stored as an ordered list and executed sequentially
    each time step.

    Usage:
        world = SimulationWorld()
        world.add_component(MyComponent(...))
        world.add_system(MySystem())
        world.step(1/60)
    """

    components: dict[type, list[Component]] = field(
        default_factory=lambda: defaultdict(list)
    )
    systems: list[System] = field(default_factory=list)
    time: float = 0.0

    # --- Component management ---

    def add_component(self, component: Component) -> None:
        """Add a component to the world."""
        self.components[type(component)].append(component)

    def remove_component(self, component: Component) -> bool:
        """Remove a specific component instance. Returns True if found."""
        comp_list = self.components.get(type(component))
        if comp_list is None:
            return False
        try:
            comp_list.remove(component)
            return True
        except ValueError:
            return False

    def get_components(self, component_type: type) -> list[Component]:
        """Get all components of a given type."""
        return self.components.get(component_type, [])

    def get_singleton(self, component_type: type) -> Component | None:
        """Get the first (and presumably only) component of a type.

        Useful for singleton components like PlayerComponent.
        Returns None if no component of that type exists.
        """
        comps = self.components.get(component_type, [])
        return comps[0] if comps else None

    def has_component_type(self, component_type: type) -> bool:
        """Check if any component of this type exists."""
        comps = self.components.get(component_type)
        return comps is not None and len(comps) > 0

    # --- System management ---

    def add_system(self, system: System) -> None:
        """Register a system. Systems execute in registration order."""
        self.systems.append(system)

    def remove_system(self, system: System) -> bool:
        """Remove a system. Returns True if found."""
        try:
            self.systems.remove(system)
            return True
        except ValueError:
            return False

    # --- Simulation stepping ---

    def step(self, dt: float) -> None:
        """Advance the simulation by one time step.

        Executes all registered systems in order, then advances
        the simulation clock.
        """
        for system in self.systems:
            system.execute(self, dt)
        self.time += dt

    def reset(self) -> None:
        """Reset the world to initial state."""
        self.components.clear()
        self.systems.clear()
        self.time = 0.0

    def __repr__(self) -> str:
        comp_counts = {
            t.__name__: len(c)
            for t, c in self.components.items()
            if len(c) > 0
        }
        return (
            f"SimulationWorld(time={self.time:.3f}, "
            f"components={comp_counts}, "
            f"systems={len(self.systems)})"
        )
