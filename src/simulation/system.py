class System:
    """Base class for all simulation systems.

    A system operates on components held by the SimulationWorld.
    Subclasses must implement execute(world, dt).

    The only contract is:
        system.execute(world: SimulationWorld, dt: float) -> None
    """

    def execute(self, world: "SimulationWorld", dt: float) -> None:
        """Execute this system for one time step.

        Args:
            world: The SimulationWorld containing all components.
            dt: Time step delta in seconds.
        """
        raise NotImplementedError(
            f"{self.__class__.__name__} must implement execute(world, dt)"
        )
