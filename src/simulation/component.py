class Component:
    """Base class for all simulation components.

    Components are plain data containers. Subclass this and add fields.
    The type system uses isinstance() checks for component lookup.

    Subclasses should use @dataclass decorator for automatic __init__.
    This base class intentionally avoids @dataclass to prevent
    metaclass conflicts with dataclass subclasses that define fields.
    """
    pass
