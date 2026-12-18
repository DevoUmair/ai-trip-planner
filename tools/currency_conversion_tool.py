from utils.currency_converter import CurrencyConverter
from typing import List, Union
import os

from langchain.tools import tool

from env_loader import load_app_env

load_app_env()

NumberLike = Union[str, int, float]


def _to_float(value: NumberLike) -> float:
    if isinstance(value, str):
        value = value.replace(",", "").strip()
    return float(value)


class CurrencyConverterTool:
    def __init__(self):
        self.api_key = os.getenv("EXCHANGE_RATE_API_KEY")
        self.currency_service = CurrencyConverter(self.api_key)
        self.currency_converter_tool_list = self._setup_tools()

    def _setup_tools(self) -> List:
        """Setup all tools for the currency converter tool"""

        @tool
        def convert_currency(amount: str, from_currency: str, to_currency: str):
            """Convert amount from one currency to another.

            Args:
                amount: Amount to convert as a numeric string (e.g. "1000").
                from_currency: Source currency code (e.g. "PKR", "USD").
                to_currency: Target currency code (e.g. "USD", "LKR").
            """
            return self.currency_service.convert(
                _to_float(amount),
                from_currency.strip().upper(),
                to_currency.strip().upper(),
            )

        return [convert_currency]
