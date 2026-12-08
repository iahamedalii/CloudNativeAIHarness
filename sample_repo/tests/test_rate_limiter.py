import unittest
from src.rate_limiter import SlidingWindowRateLimiter


class TestRateLimiter(unittest.TestCase):
    def test_enforces_exact_limit_and_window(self):
        limiter = SlidingWindowRateLimiter(max_requests=2, window_seconds=10.0)
        self.assertTrue(limiter.allow(1.0))
        self.assertTrue(limiter.allow(2.0))
        self.assertFalse(limiter.allow(3.0))
        # Exact boundary at t=11.0 (1.0 is now expired)
        self.assertTrue(limiter.allow(11.0))


if __name__ == "__main__":
    unittest.main()
