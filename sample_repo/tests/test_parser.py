import unittest
from src.parser import parse_csv_line


class TestParser(unittest.TestCase):
    def test_quoted_fields_with_commas(self):
        line = 'Tesla,"Austin, TX",Model Y,"1,200"'
        self.assertEqual(parse_csv_line(line), ["Tesla", "Austin, TX", "Model Y", "1,200"])


if __name__ == "__main__":
    unittest.main()
