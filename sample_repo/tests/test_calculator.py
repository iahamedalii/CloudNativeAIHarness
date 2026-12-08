import unittest
from src.calculator import compound_interest, safe_divide


class TestCalculator(unittest.TestCase):
    def test_compound_interest_quarterly(self):
        self.assertAlmostEqual(compound_interest(1000.0, 0.05, 2, 4), 1104.49, places=2)

    def test_safe_divide_zero_denominator(self):
        self.assertEqual(safe_divide(10, 0, default=-1.0), -1.0)
        self.assertEqual(safe_divide(10, 2), 5.0)


if __name__ == "__main__":
    unittest.main()
