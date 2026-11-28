"""The web app manifest and icons that make Add to Home Screen work."""

from __future__ import annotations

import json
import struct
from urllib.parse import urljoin

import pytest
from fastapi.testclient import TestClient

from fare_dodger.config import LiveConfig, NetworkConfig
from fare_dodger.live.match import District
from fare_dodger.live.server import create_app
from fare_dodger.live.world import World
from fare_dodger.network.timetable import Timetable

PNG_MAGIC = b"\x89PNG\r\n\x1a\n"


@pytest.fixture(scope="module")
def world(timetable: Timetable, fixture_network_config: NetworkConfig) -> World:
    return World(timetable, fixture_network_config.area)


@pytest.fixture(scope="module")
def client(world: World) -> TestClient:
    return TestClient(create_app([District("Fixture", world)], LiveConfig(seed=5)))


def png_size(data: bytes) -> tuple[int, int]:
    assert data[:8] == PNG_MAGIC
    assert data[12:16] == b"IHDR"
    width, height = struct.unpack(">II", data[16:24])
    return width, height


def test_manifest_is_served_as_manifest_json(client: TestClient) -> None:
    res = client.get("/manifest.webmanifest")
    assert res.status_code == 200
    assert res.headers["content-type"].split(";")[0] == "application/manifest+json"
    manifest = json.loads(res.text)
    assert manifest["name"] == "Bliccelő"
    assert manifest["start_url"] == "./"
    assert manifest["display"] == "standalone"
    sizes = {i["sizes"] for i in manifest["icons"]}
    assert {"192x192", "512x512"} <= sizes
    assert any(i.get("purpose") == "maskable" for i in manifest["icons"])


def test_every_manifest_icon_is_a_png_of_the_declared_size(client: TestClient) -> None:
    manifest = client.get("/manifest.webmanifest").json()
    for icon in manifest["icons"]:
        res = client.get(urljoin("/manifest.webmanifest", icon["src"]))
        assert res.status_code == 200, icon["src"]
        assert res.headers["content-type"] == "image/png"
        side = int(icon["sizes"].split("x")[0])
        assert png_size(res.content) == (side, side), icon["src"]
        assert len(res.content) < 200_000


def test_index_links_manifest_and_icons(client: TestClient) -> None:
    html = client.get("/").text
    assert 'rel="manifest" href="manifest.webmanifest"' in html
    assert 'rel="apple-touch-icon" href="icons/apple-touch-icon.png"' in html
    assert 'name="theme-color"' in html
    assert 'rel="icon"' in html


def test_apple_touch_icon_and_favicon_are_served(client: TestClient) -> None:
    res = client.get("/icons/apple-touch-icon.png")
    assert res.status_code == 200
    assert png_size(res.content) == (180, 180)
    assert client.get("/icons/favicon-32.png").status_code == 200
    svg = client.get("/icon.svg")
    assert svg.status_code == 200
    assert svg.headers["content-type"].startswith("image/svg+xml")
