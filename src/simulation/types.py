from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass(frozen=True)
class Vector2:
    """A simple 2D vector with common operations."""

    x: float = 0.0
    y: float = 0.0

    def __add__(self, other: Vector2) -> Vector2:
        return Vector2(self.x + other.x, self.y + other.y)

    def __sub__(self, other: Vector2) -> Vector2:
        return Vector2(self.x - other.x, self.y - other.y)

    def __mul__(self, scalar: float) -> Vector2:
        return Vector2(self.x * scalar, self.y * scalar)

    def __rmul__(self, scalar: float) -> Vector2:
        return self.__mul__(scalar)

    def __neg__(self) -> Vector2:
        return Vector2(-self.x, -self.y)

    def dot(self, other: Vector2) -> float:
        return self.x * other.x + self.y * other.y

    def length(self) -> float:
        return math.sqrt(self.x * self.x + self.y * self.y)

    def length_sq(self) -> float:
        return self.x * self.x + self.y * self.y

    def normalized(self) -> Vector2:
        length = self.length()
        if length < 1e-12:
            return Vector2(0.0, 0.0)
        return Vector2(self.x / length, self.y / length)

    def angle(self) -> float:
        """Angle in radians from positive x-axis."""
        return math.atan2(self.y, self.x)

    def rotate(self, radians: float) -> Vector2:
        cos_a = math.cos(radians)
        sin_a = math.sin(radians)
        return Vector2(
            self.x * cos_a - self.y * sin_a,
            self.x * sin_a + self.y * cos_a,
        )

    def to_polar(self) -> tuple[float, float]:
        """Returns (radius, angle_radians)."""
        return (self.length(), self.angle())

    @staticmethod
    def from_polar(radius: float, angle_radians: float) -> Vector2:
        return Vector2(
            radius * math.cos(angle_radians),
            radius * math.sin(angle_radians),
        )

    def __repr__(self) -> str:
        return f"Vector2({self.x:.4f}, {self.y:.4f})"
