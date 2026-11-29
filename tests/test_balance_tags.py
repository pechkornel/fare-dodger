from __future__ import annotations

from pathlib import Path

import pytest

from fare_dodger.config import LiveConfig, NetworkConfig
from fare_dodger.live import balance as bal
from fare_dodger.live.world import World
from fare_dodger.network.timetable import Timetable

ROOT = Path(__file__).parents[1]


@pytest.fixture(scope="module")
def world(timetable: Timetable, fixture_network_config: NetworkConfig) -> World:
    return World(timetable, fixture_network_config.area)


def outcome(variant: str, dodger: str, won: bool, night: bool = False) -> bal.Outcome:
    return bal.Outcome(
        variant,
        dodger,
        0,
        1,
        "22:00:00" if night else "12:00:00",
        night,
        won,
        "tagged" if won else "time up",
        None,
        0,
        0,
        mode="tags",
    )


def test_tags_batch_on_the_fixture_and_the_still_dodger_never_wins(world: World) -> None:
    cfg = LiveConfig(mode="tags", start_time="08:00:00", tag_round_real_s=60.0)
    rounds = [bal.Round(0, seed, "08:00:00") for seed in (1, 2, 3)]
    out = bal.play_batch(lambda _: world, cfg, [bal.Variant("baseline")], rounds)
    assert len(out) == 6
    assert {o.how for o in out} <= {"tagged", "time up", "on foot", "same vehicle"}
    assert all(o.mode == "tags" for o in out)
    assert all(o.ended_min is not None and o.ended_min > 0 for o in out)
    still = [o for o in out if o.dodger == "still"]
    assert not any(o.escaped for o in still)
    assert all(o.tags_done == 0 for o in still)


def test_tags_score_punishes_any_still_win() -> None:
    v = [bal.Variant("a")]
    clean = [outcome("a", "bot", w) for w in (True, False)] + [
        outcome("a", "still", False) for _ in range(20)
    ]
    dirty = [*clean[:-1], outcome("a", "still", True)]
    (good,) = bal.summarise(clean, v)
    (bad,) = bal.summarise(dirty, v)
    assert good.score == pytest.approx(0.0)
    assert bad.score == pytest.approx(10 * (1 / 20))
    assert bad.score > good.score


def test_classic_score_is_unchanged_for_classic_outcomes() -> None:
    o = [
        bal.Outcome("a", "bot", 0, 1, "12:00:00", False, True, "escaped", None, 0, 0),
        bal.Outcome("a", "still", 0, 1, "12:00:00", False, False, "on foot", 1.0, 0, 0),
    ]
    (s,) = bal.summarise(o, [bal.Variant("a")])
    assert s.score == pytest.approx(abs(1.0 - bal.TARGET))


def test_report_header_names_the_mode() -> None:
    v = [bal.Variant("a")]
    out = [outcome("a", "bot", True), outcome("a", "still", False)]
    text = bal.report(bal.summarise(out, v), v, {0: "Fixture"})
    assert "Tags" in text and "50%" in text


def test_old_rounds_csv_without_the_new_columns_still_loads(tmp_path: Path) -> None:
    path = tmp_path / "rounds.csv"
    path.write_text(
        "variant,dodger,district,seed,start,night,escaped,how,caught_min,rides,fines\n"
        "baseline,bot,0,1,12:00:00,False,True,escaped,,2,0\n",
        encoding="utf-8",
    )
    (o,) = bal.read_outcomes(path)
    assert (o.mode, o.tags_done, o.dried, o.ended_min) == ("classic", 0, 0, None)


def test_new_columns_round_trip(tmp_path: Path) -> None:
    path = tmp_path / "rounds.csv"
    o = bal.Outcome(
        "a", "bot", 0, 1, "12:00:00", False, True, "tagged", None, 1, 0, "tags", 2, 1, 7.5
    )
    bal.write_outcomes(path, [o])
    assert bal.read_outcomes(path) == [o]


def test_tags_round_minutes_use_ended_min_and_the_plan_overhead() -> None:
    cfg = LiveConfig(mode="tags", tag_plan_real_s=8.0, time_scale=9.0)
    o = bal.Outcome(
        "a", "bot", 0, 1, "12:00:00", False, True, "tagged", None, 0, 0, "tags", 1, 1, 9.0
    )
    (m,) = bal.round_minutes([o], cfg)
    assert m == pytest.approx(9.0 / 9.0 + (8.0 + 8.0) / 60)


def test_balance_tags_toml_is_valid() -> None:
    cfg = LiveConfig(mode="tags")
    variants = bal.read_variants(ROOT / "configs" / "balance-tags.toml", cfg)
    assert variants[0].name == "baseline"
    assert all(v.apply(cfg).tags_mode for v in variants)


def test_mode_picks_the_default_variants_file() -> None:
    assert bal.default_variants("tags").name == "balance-tags.toml"
    assert bal.default_variants("classic").name == "balance.toml"
    custom = Path("x.toml")
    assert bal.default_variants("tags", custom) == custom
