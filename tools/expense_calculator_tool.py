from utils.expense_calculator import Calculator
from typing import List, Union

from langchain.tools import tool


NumberLike = Union[str, int, float]


def _to_float(value: NumberLike) -> float:
    """Coerce model tool args (often strings from Groq) into floats."""
    if isinstance(value, str):
        value = value.replace(",", "").strip()
    return float(value)


class CalculatorTool:
    def __init__(self):
        self.calculator = Calculator()
        self.calculator_tool_list = self._setup_tools()

    def _setup_tools(self) -> List:
        """Setup all tools for the calculator tool"""

        @tool
        def estimate_total_hotel_cost(
            price_per_night: str,
            total_days: str,
        ) -> float:
            """Calculate total hotel cost (price_per_night * total_days).

            Args:
                price_per_night: Cost of the hotel for one night (e.g. "5000" or "5000.50").
                total_days: Number of nights/days as a numeric string (e.g. "5").
            """
            return self.calculator.multiply(
                _to_float(price_per_night),
                _to_float(total_days),
            )

        @tool
        def calculate_total_expense(costs: str) -> float:
            """Calculate total expense of the trip from a comma-separated list of costs.

            Args:
                costs: Comma-separated numbers, e.g. "1000, 2500, 300".
            """
            values = [_to_float(part) for part in costs.split(",") if part.strip()]
            return self.calculator.calculate_total(*values)

        @tool
        def calculate_daily_expense_budget(total_cost: str, days: str) -> float:
            """Calculate daily expense budget (total_cost / days).

            Args:
                total_cost: Total trip cost as a numeric string.
                days: Number of days as a numeric string.
            """
            return self.calculator.calculate_daily_budget(
                _to_float(total_cost),
                int(_to_float(days)),
            )

        return [
            estimate_total_hotel_cost,
            calculate_total_expense,
            calculate_daily_expense_budget,
        ]
