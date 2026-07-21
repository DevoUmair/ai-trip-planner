class Calculator:
    @staticmethod
    def multiply(a: float, b: float) -> float:
        """Multiply two numbers."""
        return float(a) * float(b)

    @staticmethod
    def calculate_total(*x: float) -> float:
        """Calculate sum of the given numbers."""
        return float(sum(float(v) for v in x))

    @staticmethod
    def calculate_daily_budget(total: float, days: int) -> float:
        """Calculate daily budget from total cost and days."""
        days = int(days)
        return float(total) / days if days > 0 else 0.0
