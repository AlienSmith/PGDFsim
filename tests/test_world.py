import pytest

from src.simulation import Component, System, SimulationWorld


class SimpleComponent(Component):
    """Test component with a value field. Not a dataclass to avoid inheritance issues."""
    def __init__(self, value: int = 0):
        self.value = value


class NamedComponent(Component):
    """Test component with a name field."""
    def __init__(self, name: str = "default"):
        self.name = name


class CounterSystem(System):
    def __init__(self):
        self.call_count = 0

    def execute(self, world, dt):
        self.call_count += 1
        for comp in world.get_components(SimpleComponent):
            comp.value += 1


class TestSimulationWorld:
    def test_create_world(self):
        world = SimulationWorld()
        assert world.time == 0.0
        assert len(world.systems) == 0
        assert len(world.components) == 0

    def test_add_component(self):
        world = SimulationWorld()
        comp = SimpleComponent(value=42)
        world.add_component(comp)
        assert world.has_component_type(SimpleComponent)
        assert world.get_components(SimpleComponent) == [comp]

    def test_add_multiple_components(self):
        world = SimulationWorld()
        c1 = SimpleComponent(value=1)
        c2 = SimpleComponent(value=2)
        world.add_component(c1)
        world.add_component(c2)
        assert len(world.get_components(SimpleComponent)) == 2

    def test_get_singleton(self):
        world = SimulationWorld()
        comp = SimpleComponent(value=42)
        world.add_component(comp)
        assert world.get_singleton(SimpleComponent) == comp

    def test_get_singleton_none(self):
        world = SimulationWorld()
        assert world.get_singleton(SimpleComponent) is None

    def test_remove_component(self):
        world = SimulationWorld()
        comp = SimpleComponent(value=42)
        world.add_component(comp)
        assert world.remove_component(comp) is True
        assert not world.has_component_type(SimpleComponent)

    def test_remove_nonexistent(self):
        world = SimulationWorld()
        comp = SimpleComponent(value=42)
        assert world.remove_component(comp) is False

    def test_add_system(self):
        world = SimulationWorld()
        system = CounterSystem()
        world.add_system(system)
        assert len(world.systems) == 1

    def test_remove_system(self):
        world = SimulationWorld()
        system = CounterSystem()
        world.add_system(system)
        assert world.remove_system(system) is True
        assert len(world.systems) == 0

    def test_step_executes_systems(self):
        world = SimulationWorld()
        comp = SimpleComponent(value=0)
        world.add_component(comp)
        system = CounterSystem()
        world.add_system(system)

        world.step(1.0)
        assert comp.value == 1
        assert world.time == 1.0

        world.step(1.0)
        assert comp.value == 2
        assert world.time == 2.0

    def test_system_execution_order(self):
        world = SimulationWorld()
        order = []

        class SystemA(System):
            def execute(self, world, dt):
                order.append("A")

        class SystemB(System):
            def execute(self, world, dt):
                order.append("B")

        world.add_system(SystemA())
        world.add_system(SystemB())
        world.step(1.0)
        assert order == ["A", "B"]

    def test_reset(self):
        world = SimulationWorld()
        world.add_component(SimpleComponent(value=42))
        world.add_system(CounterSystem())
        world.step(1.0)
        world.reset()
        assert world.time == 0.0
        assert len(world.components) == 0
        assert len(world.systems) == 0

    def test_multiple_component_types(self):
        world = SimulationWorld()
        tc = SimpleComponent(value=10)
        ac = NamedComponent(name="test")
        world.add_component(tc)
        world.add_component(ac)

        assert world.get_components(SimpleComponent) == [tc]
        assert world.get_components(NamedComponent) == [ac]
