"""Bounty Hunter bots for Tags rounds.

Task 6 of the Tags plan fills this in (scrubbing wet tags, guarding spots). Until then
:class:`TagHunters` plays exactly like the classic bots and scrubs nothing.
"""

from __future__ import annotations

import random

from fare_dodger.config import LiveConfig
from fare_dodger.live.bots import BountyHunters
from fare_dodger.live.tags import TagBoard, TagEvent
from fare_dodger.live.world import World


class TagHunters(BountyHunters):
    def __init__(
        self,
        world: World,
        cfg: LiveConfig,
        starts: list[int],
        rng: random.Random,
        board: TagBoard,
    ) -> None:
        super().__init__(world, cfg, starts, rng)
        self.board = board

    def on_tag_event(self, ev: TagEvent) -> None:
        """Told about every tag event of the round (no-op until task 6)."""

    def scrubbers(self) -> list[int]:
        """Indices of the bot hunters holding the action key this substep."""
        return []
