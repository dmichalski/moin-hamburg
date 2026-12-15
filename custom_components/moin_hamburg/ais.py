"""The optional ships: every five minutes one request to Open Waters for the vessels in the harbour window.

Only with the option switched on. Sent: the window (ships.WINDOW) and a User-Agent that names the integration, as
Open Waters asks of every client; no key, no account. Personal use is free. After several failed requests in a row
a repair issue says so, and the first good answer takes it away. The picture is redrawn only when the set of big
ships to show changes.

Until version 1.0 the ships came from aisstream.io over a websocket with a key; aisstream.io closes at the end of
2026.
"""
from __future__ import annotations

import asyncio
import datetime as dt
from collections.abc import Awaitable, Callable

import aiohttp
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.util import dt as dt_util

from . import issues, ships
from .const import ISSUE_AIS_FAILING, LOGGER

INTERVAL = dt.timedelta(minutes=5)
TIMEOUT = 30                # seconds for one request
FAILURES_FOR_ISSUE = 5      # requests in a row: about 25 minutes
HOMEPAGE = 'https://github.com/dmichalski/moin-hamburg'


class ShipWatch:
    def __init__(self, hass: HomeAssistant, on_change: Callable[[], Awaitable[None]],
                 entry_id: str | None = None) -> None:
        self.hass, self.on_change, self.entry_id = hass, on_change, entry_id
        self.version = '?'                     # set from the manifest once the integration is loaded
        self.harbour = ships.Harbour()
        self.failures = 0                      # requests in a row that failed
        self.last_answer: dt.datetime | None = None
        self.last_error: str | None = None
        self.stopped = False                   # the entry was unloaded: a poll still running drops its answer
        self._shown: frozenset = frozenset()

    @property
    def user_agent(self) -> str:
        return f'MoinHamburg/{self.version} (+{HOMEPAGE})'

    @property
    def attribution(self) -> str | None:
        return self.harbour.attribution or None

    def shown(self) -> frozenset:
        return self.harbour.shown(dt_util.utcnow())

    async def poll(self, _now: dt.datetime | None = None) -> None:
        """Ask once; called right after the start and then every INTERVAL."""
        try:
            async with asyncio.timeout(TIMEOUT):
                response = await async_get_clientsession(self.hass).get(
                    ships.URL, params=ships.query(), headers={'User-Agent': self.user_agent})
                response.raise_for_status()
                answer = await response.json(content_type=None)
            if self.stopped:
                return
            self.harbour.update(answer)
        except (aiohttp.ClientError, TimeoutError, ValueError, TypeError, KeyError, AttributeError) as err:
            if self.stopped:
                return
            # Ships seen before the failure age meanwhile and the picture drops them; what it shows now is what
            # the next good answer is compared with.
            self._shown = self.shown()
            self.failures += 1
            self.last_error = str(err) or type(err).__name__
            LOGGER.debug('Open Waters did not answer: %s', self.last_error)
            if self.failures == FAILURES_FOR_ISSUE:
                issues.async_raise(self.hass, ISSUE_AIS_FAILING, self.entry_id)
            return
        self.last_answer, self.last_error = dt_util.utcnow(), None
        if self.failures:
            self.failures = 0
            issues.async_clear(self.hass, ISSUE_AIS_FAILING)
        shown = self.shown()
        if shown != self._shown:
            self._shown = shown
            await self.on_change()

    def diagnostics(self) -> dict:
        return {'source': ships.URL, 'failures': self.failures, 'last_error': self.last_error,
                'last_answer': self.last_answer.isoformat() if self.last_answer else None,
                **self.harbour.summary(dt_util.utcnow())}
