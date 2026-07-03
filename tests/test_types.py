import math
import pytest

from src.simulation.types import Vector2


class TestVector2:
    def test_creation(self):
        v = Vector2(3.0, 4.0)
        assert v.x == 3.0
        assert v.y == 4.0

    def test_default_zero(self):
        v = Vector2()
        assert v.x == 0.0
        assert v.y == 0.0

    def test_add(self):
        a = Vector2(1, 2)
        b = Vector2(3, 4)
        assert a + b == Vector2(4, 6)

    def test_sub(self):
        a = Vector2(5, 7)
        b = Vector2(2, 3)
        assert a - b == Vector2(3, 4)

    def test_mul_scalar(self):
        v = Vector2(2, 3)
        assert v * 2 == Vector2(4, 6)
        assert 2 * v == Vector2(4, 6)

    def test_neg(self):
        v = Vector2(1, -2)
        assert -v == Vector2(-1, 2)

    def test_dot(self):
        a = Vector2(1, 0)
        b = Vector2(0, 1)
        assert a.dot(b) == 0.0
        assert a.dot(a) == 1.0

    def test_length(self):
        v = Vector2(3, 4)
        assert v.length() == 5.0

    def test_length_sq(self):
        v = Vector2(3, 4)
        assert v.length_sq() == 25.0

    def test_normalized(self):
        v = Vector2(3, 4)
        n = v.normalized()
        assert abs(n.length() - 1.0) < 1e-12
        assert abs(n.x - 0.6) < 1e-12
        assert abs(n.y - 0.8) < 1e-12

    def test_normalized_zero(self):
        v = Vector2(0, 0)
        n = v.normalized()
        assert n == Vector2(0, 0)

    def test_angle(self):
        assert abs(Vector2(1, 0).angle() - 0.0) < 1e-12
        assert abs(Vector2(0, 1).angle() - math.pi / 2) < 1e-12
        assert abs(Vector2(-1, 0).angle() - math.pi) < 1e-12

    def test_rotate(self):
        v = Vector2(1, 0)
        rotated = v.rotate(math.pi / 2)
        assert abs(rotated.x) < 1e-12
        assert abs(rotated.y - 1.0) < 1e-12

    def test_to_polar(self):
        r, theta = Vector2(1, 1).to_polar()
        assert abs(r - math.sqrt(2)) < 1e-12
        assert abs(theta - math.pi / 4) < 1e-12

    def test_from_polar(self):
        v = Vector2.from_polar(1.0, math.pi / 4)
        assert abs(v.x - math.sqrt(2) / 2) < 1e-12
        assert abs(v.y - math.sqrt(2) / 2) < 1e-12

    def test_immutable(self):
        v = Vector2(1, 2)
        with pytest.raises(AttributeError):
            v.x = 5  # frozen dataclass
