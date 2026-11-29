"""compose.yaml trusts CF-Connecting-IP from the tunnel container's fixed address only."""

import re
from pathlib import Path

COMPOSE = (Path(__file__).resolve().parents[1] / "compose.yaml").read_text(encoding="utf-8")


def _default(var: str) -> str:
    """The innermost default of ``${VAR:-...}`` in compose.yaml."""
    match = re.search(r"\$\{" + var + r":-([^}]*)\}", COMPOSE)
    assert match, var
    value = match.group(1)
    inner = re.fullmatch(r"\$\{\w+:-(.*)", value)
    return inner.group(1) if inner else value


def test_game_is_published_on_loopback_by_default() -> None:
    assert '"${GAME_BIND:-127.0.0.1}:8001:8001"' in COMPOSE


def test_trusted_proxies_default_to_the_tunnel_address() -> None:
    line = next(x for x in COMPOSE.splitlines() if "FARE_DODGER_TRUSTED_PROXIES:" in x)
    assert "${TUNNEL_IP:-10.213.77.10}" in line
    assert _default("TUNNEL_IP") == "10.213.77.10"


def test_tunnel_has_its_fixed_address_inside_the_subnet() -> None:
    assert "ipv4_address: ${TUNNEL_IP:-10.213.77.10}" in COMPOSE
    assert _default("GAME_SUBNET") == "10.213.77.0/24"
    import ipaddress

    net = ipaddress.ip_network(_default("GAME_SUBNET"))
    assert ipaddress.ip_address(_default("TUNNEL_IP")) in net
