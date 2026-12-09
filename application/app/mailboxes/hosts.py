"""Which mail servers a mailbox may point at, so the portal cannot be aimed at its own network."""

import asyncio
import ipaddress
import socket
from collections.abc import Awaitable, Callable, Sequence

Resolver = Callable[[str, int], Awaitable[list[str]]]


async def system_resolver(host: str, port: int) -> list[str]:
    try:
        found = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError):
        return []
    return list(dict.fromkeys(item[4][0] for item in found))


def is_internal(address: str) -> bool:
    try:
        ip = ipaddress.ip_address(address.split("%")[0])
    except ValueError:
        return True
    return (ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast
            or ip.is_unspecified)


async def check_host(host: str, port: int, allowed: Sequence[str], resolve: Resolver) -> str | None:
    """None when the host may be used, otherwise the reason in words for the form."""
    listed = host.lower() in {item.lower() for item in allowed}
    if allowed and not listed:
        return "This mail server is not on the allowed list."
    addresses = await resolve(host, port)
    if not addresses:
        return "This mail server name could not be found."
    if not listed and any(is_internal(address) for address in addresses):
        return "This mail server is on a private or internal network. Ask the Admin to allow it."
    return None
