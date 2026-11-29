from __future__ import annotations

import pytest

from fare_dodger.config import LiveConfig, NetworkConfig
from fare_dodger.live.game import Role, Status
from fare_dodger.live.match import District, Match, Team
from fare_dodger.live.world import World
from fare_dodger.network.timetable import Timetable

TAGS = LiveConfig(mode="tags", inspected_share=0.0, regulation_rounds=20)
CLASSIC = LiveConfig(inspected_share=0.0, regulation_rounds=20)
ME = ("p", "you")


@pytest.fixture(scope="module")
def world(timetable: Timetable, fixture_network_config: NetworkConfig) -> World:
    return World(timetable, fixture_network_config.area)


def make(
    world: World,
    cfg: LiveConfig = TAGS,
    teams: list[Team] | None = None,
    size: int = 1,
) -> Match:
    return Match([District("A", world)], cfg, seed=3, teams=teams, size=size)


def finish(match: Match, dodgers_win: bool, tags: int = 0, spend: int = 0) -> None:
    """End the round by setting the status (as the live tests do)."""
    game = match.game
    for runner in game.runners:
        runner.tags_done = tags
        runner.traveller.money -= spend
    game.status = Status.TAGGED if dodgers_win else Status.TIME_UP
    match.update()


def pocket(match: Match) -> int:
    return match.game.runners[0].traveller.money


def test_win_pays_1500_and_loss_streak_climbs(world: World) -> None:
    match = make(world)
    assert pocket(match) == 1000
    finish(match, True)
    bank = 1000 + 1500
    assert match.bank[ME] == bank
    assert match.next_round()
    assert pocket(match) == bank
    # The human's team now loses round after round (the Dodgers, the human, run out of time).
    for pay in (900, 1200, 1500, 1800, 1800):
        finish(match, False)
        bank = min(bank + pay, 6000)
        assert match.bank[ME] == bank
        assert match.view("you")["money"] == {"bank": bank, "earned": pay}
        assert match.next_round()


def test_streak_resets_on_a_win(world: World) -> None:
    match = make(world)
    finish(match, False)  # 900
    match.next_round()
    finish(match, False)  # 1200
    match.next_round()
    finish(match, True)
    assert match.view("you")["money"]["earned"] == 1500
    match.next_round()
    before = match.bank[ME]
    finish(match, False)
    assert match.bank[ME] - before == 900


def test_money_left_carries_and_bonus_per_tag(world: World) -> None:
    match = make(world)
    finish(match, True, tags=2, spend=400)
    # 1000 - 400 left, + 1500 win + 2 * 300 for the tags
    assert match.bank[ME] == 600 + 1500 + 600
    assert match.view("you")["money"]["earned"] == 1500 + 600
    match.next_round()
    assert pocket(match) == match.bank[ME]


def test_cap(world: World) -> None:
    match = make(world)
    match.game.runners[0].traveller.money = 5900
    finish(match, True)
    assert match.bank[ME] == 6000
    match.next_round()
    assert pocket(match) == 6000


def test_start_money_is_capped_too(world: World) -> None:
    match = make(world, TAGS.model_copy(update={"tag_money_max_ft": 800}))
    assert pocket(match) == 800


def test_humans_keep_their_money_across_a_side_switch(world: World) -> None:
    match = make(world, TAGS.model_copy(update={"regulation_rounds": 2}))
    finish(match, True)
    bank = match.bank[ME]
    assert match.next_round()
    assert match.game.role is Role.HUNTER
    finish(match, True)  # the bots (Dodgers) win: the human's team loses once
    assert match.bank[ME] == bank + 900
    assert match.view("you")["money"]["bank"] == bank + 900


def test_teams_of_two_with_bots(world: World) -> None:
    teams = [Team("A", [("a", "Ann"), ("b", "Bob")]), Team("B", [("c", "Cy")])]
    match = make(world, teams=teams, size=2)
    finish(match, True, tags=1)
    assert match.bank[("p", "a")] == 1000 + 1500 + 300
    assert match.bank[("p", "b")] == 1000 + 1500 + 300
    assert match.bank[("p", "c")] == 1900
    assert match.bank[("bot", "1", "0")] == 1900  # team B's one bot
    assert match.view("c")["money"] == {"bank": 1900, "earned": 900}
    assert match.next_round()
    assert [r.traveller.money for r in match.game.runners] == [2800, 2800]
    assert match.view("c")["money"] == {"bank": 1900, "earned": None}


def test_classic_never_touches_money(world: World) -> None:
    match = make(world, CLASSIC)
    for won in (True, False, True, False):
        assert pocket(match) == CLASSIC.start_money_ft
        for runner in match.game.runners:
            runner.caught = not won
        match.game.status = Status.ESCAPED if won else Status.CAUGHT
        match.update()
        assert match.bank == {}
        view = match.view("you")
        assert view["mode"] == "classic"
        assert view["money"] is None
        assert match.next_round()
    assert pocket(match) == CLASSIC.start_money_ft


def test_view_mode_in_tags(world: World) -> None:
    view = make(world).view("you")
    assert view["mode"] == "tags"
    assert view["money"] == {"bank": 1000, "earned": None}
