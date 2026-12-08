import unittest
from src.scheduler import merge_intervals


class TestScheduler(unittest.TestCase):
    def test_unsorted_and_touching_intervals(self):
        intervals = [(5, 8), (1, 3), (3, 5), (10, 12)]
        self.assertEqual(merge_intervals(intervals), [(1, 8), (10, 12)])


if __name__ == "__main__":
    unittest.main()
