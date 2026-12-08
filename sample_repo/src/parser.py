"""Lightweight CSV line parser supporting quoted fields."""


def parse_csv_line(line: str) -> list[str]:
    """Parse a single CSV line, respecting double-quoted fields containing commas."""
    # BUG: naive split breaks on quoted commas like '"San Francisco, CA",USA'
    return [part.strip() for part in line.split(",")]
