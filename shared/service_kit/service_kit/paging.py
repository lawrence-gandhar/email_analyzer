"""One page of a long list."""

from math import ceil
from urllib.parse import urlencode

from ui_kit import Page

PAGE_SIZE = 25


def window(total: int, number: int) -> tuple[int, int, int]:
    """The page shown (kept within range), the number of pages and the first item's position."""
    pages = max(1, ceil(total / PAGE_SIZE))
    current = min(max(number, 1), pages)
    return current, pages, (current - 1) * PAGE_SIZE


def link(path: str, **query) -> str:
    """The address with the given query values; empty and first-page ones are left out."""
    kept = {name: value for name, value in query.items() if value not in ("", None, 1)}
    return f"{path}?{urlencode(kept)}" if kept else path


def paged(items: list, number: int, base_url: str, param: str = "page") -> tuple[list, Page]:
    current, pages, start = window(len(items), number)
    return items[start:start + PAGE_SIZE], Page(current, pages, base_url, param)
