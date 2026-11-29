"""The bot Dodger for Tags rounds.

Task 7 of the Tags plan fills this in (going to spots and holding there). Until then
:class:`TagDodgerBot` plays exactly like the classic :class:`BotDodger`.
"""

from __future__ import annotations

from fare_dodger.live.dodger_bot import BotDodger


class TagDodgerBot(BotDodger):
    """A Dodger bot that will play for the tags."""
