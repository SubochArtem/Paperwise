import ipaddress

LOCAL_HOST_SUFFIXES = (".localhost", ".local", ".internal")

# Global by IANA, but reachable from inside the VM: Azure WireServer (instance metadata, extension
# config, DNS) answers on it without auth.
BLOCKED_NETWORKS = (ipaddress.ip_network("168.63.129.16/32"),)

# NAT64 well-known prefix (RFC 6052): on a NAT64 network it routes to the embedded IPv4 address.
NAT64_NETWORK = ipaddress.ip_network("64:ff9b::/96")
IPV4_COMPATIBLE_NETWORK = ipaddress.ip_network("::/96")


def _embedded_ipv4(ip: ipaddress.IPv6Address) -> ipaddress.IPv4Address | None:
    if ip.ipv4_mapped is not None:
        return ip.ipv4_mapped
    if ip in NAT64_NETWORK or ip in IPV4_COMPATIBLE_NETWORK:
        return ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF)
    return None


def is_public_ip(address: str) -> bool:
    ip: ipaddress.IPv4Address | ipaddress.IPv6Address = ipaddress.ip_address(
        address.split("%", 1)[0]
    )
    if isinstance(ip, ipaddress.IPv6Address):
        ip = _embedded_ipv4(ip) or ip
    if any(ip in network for network in BLOCKED_NETWORKS):
        return False
    return ip.is_global and not ip.is_multicast


def is_private_host(host: str) -> bool:
    """True for hosts that are internal on sight: private IP literals and local names.

    Public-looking names can still resolve to private addresses; the HTTP client checks those.
    """
    name = host.strip("[]").rstrip(".").lower()
    try:
        return not is_public_ip(name)
    except ValueError:
        return name == "localhost" or name.endswith(LOCAL_HOST_SUFFIXES) or "." not in name
