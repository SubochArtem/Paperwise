import pytest

from app.shared.network import is_private_host, is_public_ip


@pytest.mark.parametrize(
    ("address", "public"),
    [
        ("8.8.8.8", True),
        ("2606:4700:4700::1111", True),
        ("127.0.0.1", False),
        ("10.0.0.1", False),
        ("172.16.0.1", False),
        ("192.168.1.1", False),
        ("169.254.169.254", False),
        ("100.64.0.1", False),
        ("0.0.0.0", False),
        ("224.0.0.1", False),
        ("::1", False),
        ("fe80::1%eth0", False),
        ("fd00::1", False),
        ("::ffff:127.0.0.1", False),
        ("168.63.129.16", False),
        ("::ffff:168.63.129.16", False),
        ("64:ff9b::a83f:8110", False),
        ("64:ff9b::7f00:1", False),
        ("64:ff9b::808:808", True),
        ("::a83f:8110", False),
        ("::", False),
        ("2002:a83f:8110::1", False),
    ],
)
def test_is_public_ip(address: str, public: bool) -> None:
    assert is_public_ip(address) is public


@pytest.mark.parametrize(
    ("host", "private"),
    [
        ("hooks.example.com", False),
        ("93.184.216.34", False),
        ("localhost", True),
        ("LOCALHOST.", True),
        ("paperwise.localhost", True),
        ("printer.local", True),
        ("api.internal", True),
        ("postgres", True),
        ("10.0.0.1", True),
        ("[::1]", True),
        ("168.63.129.16", True),
    ],
)
def test_is_private_host(host: str, private: bool) -> None:
    assert is_private_host(host) is private
