from unittest import TestCase
from unittest.mock import patch

from fastapi import HTTPException

from app.limits import RateLimit


class LimitTests(TestCase):
    @patch("app.limits.monotonic")
    def test_rolling_window_and_independent_users(self, clock):
        limit = RateLimit(60)
        clock.return_value = 0
        limit.check("first", 2)
        clock.return_value = 10
        limit.check("first", 2)
        with self.assertRaises(HTTPException) as error:
            limit.check("first", 2)
        self.assertEqual(error.exception.headers["Retry-After"], "50")
        limit.check("second", 2)
        clock.return_value = 60
        limit.check("first", 2)
        with self.assertRaises(HTTPException):
            limit.check("first", 2)

    @patch("app.limits.monotonic")
    def test_capacity_preserves_active_limits(self, clock):
        limit = RateLimit(60, capacity=1)
        clock.return_value = 0
        limit.check("first", 1)
        with self.assertRaises(HTTPException) as error:
            limit.check("second", 1)
        self.assertEqual(error.exception.status_code, 503)
        clock.return_value = 60
        limit.check("second", 1)
