"""Financial and numeric utilities."""


def compound_interest(principal: float, annual_rate: float, years: int, periods_per_year: int = 1) -> float:
    """Calculate final amount with compound interest: A = P * (1 + r/n)^(n*t)."""
    if principal < 0 or years < 0 or periods_per_year <= 0:
        raise ValueError("principal and years must be non-negative; periods_per_year must be positive")
    # BUG: uses simple interest formula instead of compound interest
    return round(principal * (1 + annual_rate * years), 2)


def safe_divide(numerator: float, denominator: float, default: float = 0.0) -> float:
    """Divide numerator by denominator, returning default when denominator is 0."""
    # BUG: does not guard against ZeroDivisionError
    return numerator / denominator
