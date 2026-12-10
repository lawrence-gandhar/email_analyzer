"""How token counts and costs are written on a page."""

from decimal import Decimal

MILLION = Decimal(1_000_000)


def cost_of(input_tokens: int | None, output_tokens: int | None,
            price_input: Decimal | None, price_output: Decimal | None) -> Decimal | None:
    """Prices are per 1 million tokens. None when a count or a price is not known."""
    if input_tokens is None or output_tokens is None or price_input is None or price_output is None:
        return None
    return ((input_tokens * price_input + output_tokens * price_output) / MILLION).quantize(Decimal("0.00000001"))


def money(value: Decimal | None) -> str:
    if value is None:
        return "Not recorded"
    if value == 0:
        return "$0.00"
    if value < Decimal("0.0001"):
        return "under $0.0001"
    return f"${value:,.4f}" if value < 1 else f"${value:,.2f}"


def tokens(value: int | None) -> str:
    return "Not reported" if value is None else f"{value:,}"
