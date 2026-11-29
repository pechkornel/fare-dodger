"""Which address a socket counts as: the peer, or ``CF-Connecting-IP`` from a trusted proxy."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from fare_dodger.config import LiveConfig, NetworkConfig
from fare_dodger.live.match import District
from fare_dodger.live.server import (
    DEFAULT_TRUSTED_PROXIES,
    Limits,
    address_key,
    client_ip,
    create_app,
    parse_networks,
)
from fare_dodger.live.world import World
from fare_dodger.network.timetable import Timetable

TRUSTED = parse_networks(DEFAULT_TRUSTED_PROXIES)
CF = {"cf-connecting-ip": "203.0.113.7"}


@pytest.mark.parametrize(
    "peer",
    ["127.0.0.1", "::1", "10.1.2.3", "172.18.0.4", "192.168.1.9", "fd12::5", "::ffff:172.18.0.4"],
)
def test_a_trusted_proxy_is_believed(peer: str) -> None:
    assert client_ip(CF, peer, TRUSTED) == "203.0.113.7"


@pytest.mark.parametrize("peer", ["198.51.100.20", "8.8.8.8", "2001:db8::1", "172.32.0.1"])
def test_an_untrusted_peer_cannot_set_the_address(peer: str) -> None:
    assert client_ip(CF, peer, TRUSTED) == peer


def test_the_peer_is_used_without_the_header_or_with_a_bad_one() -> None:
    assert client_ip({}, "10.0.0.2", TRUSTED) == "10.0.0.2"
    assert client_ip({"cf-connecting-ip": "not an ip"}, "10.0.0.2", TRUSTED) == "10.0.0.2"
    assert client_ip({"cf-connecting-ip": "  "}, "10.0.0.2", TRUSTED) == "10.0.0.2"


def test_a_missing_or_unparsable_peer_is_never_trusted() -> None:
    assert client_ip(CF, None, TRUSTED) == "?"
    assert client_ip(CF, "testclient", TRUSTED) == "testclient"
    assert client_ip(CF, "", TRUSTED) == "?"


def test_trusted_proxies_come_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("FARE_DODGER_TRUSTED_PROXIES", raising=False)
    assert Limits.from_env().trusted_proxies == TRUSTED
    monkeypatch.setenv("FARE_DODGER_TRUSTED_PROXIES", "203.0.113.0/24, 2001:db8::/32")
    only = Limits.from_env().trusted_proxies
    assert client_ip(CF, "203.0.113.50", only) == "203.0.113.7"
    assert client_ip(CF, "10.0.0.1", only) == "10.0.0.1"
    # Empty (what compose passes for an unset variable) means the default, not nobody.
    monkeypatch.setenv("FARE_DODGER_TRUSTED_PROXIES", "")
    assert Limits.from_env().trusted_proxies == TRUSTED
    monkeypatch.setenv("FARE_DODGER_TRUSTED_PROXIES", "  ")
    assert Limits.from_env().trusted_proxies == TRUSTED
    # "none" trusts nobody.
    for word in ("none", "NONE", " None "):
        monkeypatch.setenv("FARE_DODGER_TRUSTED_PROXIES", word)
        assert Limits.from_env().trusted_proxies == ()


def test_empty_resume_settings_fall_back_to_the_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FARE_DODGER_RESUME_S", "")
    monkeypatch.setenv("FARE_DODGER_RESUME_SOLO_S", " ")
    limits = Limits.from_env()
    assert limits.resume_s == 60.0
    assert limits.resume_solo_s == 120.0
    monkeypatch.setenv("FARE_DODGER_RESUME_S", "15")
    assert Limits.from_env().resume_s == 15.0


NUMBERS = {
    "FARE_DODGER_MAX_MATCHES": ("max_matches", 20),
    "FARE_DODGER_MAX_MATCHES_PER_IP": ("max_per_ip", 2),
    "FARE_DODGER_IDLE_S": ("idle_s", 120.0),
    "FARE_DODGER_RESUME_S": ("resume_s", 60.0),
    "FARE_DODGER_RESUME_SOLO_S": ("resume_solo_s", 120.0),
}


@pytest.mark.parametrize("name", sorted(NUMBERS))
def test_every_empty_number_setting_falls_back_to_its_default(
    monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    monkeypatch.setenv(name, "")
    field, default = NUMBERS[name]
    assert getattr(Limits.from_env(), field) == default


@pytest.mark.parametrize("name", sorted(NUMBERS))
@pytest.mark.parametrize("bad", ["nan", "inf", "-inf", "0", "-5", "lots"])
def test_a_number_setting_must_be_finite_and_positive(
    monkeypatch: pytest.MonkeyPatch, name: str, bad: str
) -> None:
    # With inf or nan an away seat would never be dropped: refuse at startup instead.
    monkeypatch.setenv(name, bad)
    with pytest.raises(ValueError, match=name):
        Limits.from_env()


@pytest.mark.parametrize("name", ["FARE_DODGER_MAX_MATCHES", "FARE_DODGER_MAX_MATCHES_PER_IP"])
@pytest.mark.parametrize("bad", ["0.5", "2.5"])
def test_a_room_cap_must_be_a_whole_number(
    monkeypatch: pytest.MonkeyPatch, name: str, bad: str
) -> None:
    # Rounding 0.5 down would give a cap of 0 and refuse every game.
    monkeypatch.setenv(name, bad)
    with pytest.raises(ValueError, match=name):
        Limits.from_env()


@pytest.fixture(scope="module")
def world(timetable: Timetable, fixture_network_config: NetworkConfig) -> World:
    return World(timetable, fixture_network_config.area)


def test_the_server_ignores_the_header_from_an_untrusted_peer(world: World) -> None:
    app = create_app([District("X", world)], LiveConfig(seed=1), Limits(max_per_ip=1))
    # The peer is a public address: whatever it claims in the header, it is one address.
    one = {"cf-connecting-ip": "1.1.1.1"}
    two = {"cf-connecting-ip": "2.2.2.2"}
    with (
        TestClient(app, client=("198.51.100.20", 5000)) as client,
        client.websocket_connect("/ws", headers=one) as first,
    ):
        first.send_json({"type": "create", "size": 1, "name": "Ann"})
        assert first.receive_json()["type"] == "welcome"
        with client.websocket_connect("/ws", headers=two) as second:
            second.send_json({"type": "create", "size": 1, "name": "Bob"})
            assert "already in 1 games" in second.receive_json()["message"]


@pytest.mark.parametrize(
    ("text", "key"),
    [
        ("203.0.113.7", "203.0.113.7"),
        ("2001:db8:1:2::1", "2001:db8:1:2::/64"),
        ("2001:db8:1:2:ffff::9", "2001:db8:1:2::/64"),
        ("2001:db8:1:3::1", "2001:db8:1:3::/64"),
        ("::ffff:203.0.113.7", "203.0.113.7"),
        ("::1", "::/64"),
        ("?", "?"),
        ("testclient", "testclient"),
    ],
)
def test_address_key_groups_ipv6_by_its_64(text: str, key: str) -> None:
    assert address_key(text) == key


def _create_status(client: TestClient, header: str) -> str:
    """``welcome`` or the refusal message of a ``create`` that claims ``header`` as its address."""
    with client.websocket_connect("/ws", headers={"cf-connecting-ip": header}) as ws:
        ws.send_json({"type": "create", "size": 1, "name": "P"})
        msg = ws.receive_json()
        return str(msg.get("message", msg["type"]))


def test_the_cap_counts_an_ipv6_client_by_its_64(world: World) -> None:
    app = create_app([District("X", world)], LiveConfig(seed=1), Limits(max_per_ip=1))
    with TestClient(app, client=("172.18.0.3", 5000)) as client:
        assert _create_status(client, "2001:db8:1:2::1") == "welcome"
        assert "already in 1 games" in _create_status(client, "2001:db8:1:2::2")
        assert _create_status(client, "2001:db8:1:3::1") == "welcome"


def test_the_cap_treats_an_ipv4_mapped_address_as_the_ipv4_one(world: World) -> None:
    app = create_app([District("X", world)], LiveConfig(seed=1), Limits(max_per_ip=1))
    with TestClient(app, client=("172.18.0.3", 5000)) as client:
        assert _create_status(client, "203.0.113.7") == "welcome"
        assert "already in 1 games" in _create_status(client, "::ffff:203.0.113.7")
