"""The optional AIS feed: one websocket to aisstream.io for the harbour window, open while Moin Hamburg runs.

Only with an API key in the options. Sent: the key and the window (ships.WINDOW). Received: the AIS reports of the
ships in it, as binary or text frames. A dropped connection is opened again after a pause that grows from ten
seconds to ten minutes; after several attempts in a row without a single report, a repair issue says so (a revoked
key looks like that). The picture is redrawn only when the set of big ships to show changes; the quarter-hour
updates notice ships that left.

aisstream.io is free and promises nothing: at busy times it takes half a minute to accept a connection.
"""
from __future__ import annotations

import asyncio
import datetime as dt
import json
from collections.abc import Awaitable, Callable

import aiohttp
from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.util import dt as dt_util

from . import ships
from .const import DOMAIN, ISSUE_AIS_FAILING, LOGGER

# The key check in the options waits less than the 30 seconds after which reverse proxies commonly give up.
CHECK_TIMEOUT = 25                # seconds
RETRY_FIRST, RETRY_MAX = 10, 600  # seconds
FAILURES_FOR_ISSUE = 5            # attempts in a row without a report: about five minutes


class Refused(Exception):
    """aisstream.io answered with an error or closed the connection."""


class AisFeed:
    def __init__(self, hass: HomeAssistant, key: str, on_change: Callable[[], Awaitable[None]]) -> None:
        self.hass, self.key, self.on_change = hass, key, on_change
        self.harbour = ships.Harbour()
        self.connected = False
        self.messages = 0
        self.last_message: dt.datetime | None = None
        self.last_error: str | None = None
        self.failures = 0                # attempts in a row that brought no report
        self._shown: frozenset = frozenset()

    def shown(self) -> frozenset:
        return self.harbour.shown(dt_util.utcnow())

    async def run(self) -> None:
        """Keep the connection; runs until Home Assistant cancels it with the config entry."""
        delay = RETRY_FIRST
        while True:
            heard = self.messages
            try:
                await self._listen()
            except (aiohttp.ClientError, TimeoutError, ValueError, Refused) as err:
                self.last_error = str(err).replace(self.key, '**REDACTED**') or type(err).__name__
                LOGGER.debug('AIS connection ended: %s', self.last_error)
            except Exception:  # a bug must not end the feed for good
                self.last_error = 'unexpected error, see the log'
                LOGGER.exception('AIS feed failed')
            self.connected = False
            if self.messages > heard:
                delay = RETRY_FIRST
            else:
                delay = min(delay * 2, RETRY_MAX)
                self.failures += 1
                if self.failures == FAILURES_FOR_ISSUE:
                    ir.async_create_issue(self.hass, DOMAIN, ISSUE_AIS_FAILING, is_fixable=False,
                                          severity=ir.IssueSeverity.WARNING, translation_key=ISSUE_AIS_FAILING)
            await asyncio.sleep(delay)

    async def _listen(self) -> None:
        async with async_get_clientsession(self.hass).ws_connect(ships.URL, heartbeat=60, compress=15) as ws:
            await ws.send_json(ships.subscription(self.key))
            async for msg in ws:
                if msg.type in (aiohttp.WSMsgType.TEXT, aiohttp.WSMsgType.BINARY):
                    await self._handle(json.loads(msg.data))
                elif msg.type == aiohttp.WSMsgType.ERROR:
                    raise Refused(str(ws.exception()))
            raise Refused(f'closed by the server ({ws.close_code})')

    async def _handle(self, data) -> None:
        if isinstance(data, dict) and data.get('error'):
            raise Refused(str(data['error']))
        now = dt_util.utcnow()
        self.connected, self.last_error = True, None
        if self.failures:
            self.failures = 0
            ir.async_delete_issue(self.hass, DOMAIN, ISSUE_AIS_FAILING)
        self.messages += 1
        self.last_message = now
        self.harbour.feed(data, now)
        shown = self.harbour.shown(now)
        if shown != self._shown:
            self._shown = shown
            await self.on_change()

    def diagnostics(self) -> dict:
        return {'connected': self.connected, 'messages': self.messages, 'failures': self.failures,
                'last_message': self.last_message.isoformat() if self.last_message else None,
                'last_error': self.last_error, **self.harbour.summary(dt_util.utcnow())}


async def async_check_key(hass: HomeAssistant, key: str) -> str | None:
    """None if aisstream.io takes the key, else the error for the options form.

    Only a clear answer counts against the key: a closed connection or an error message. If aisstream.io is merely
    too slow to answer in time, the key is taken; should it be wrong, the repair issue tells later.
    """
    try:
        async with asyncio.timeout(CHECK_TIMEOUT):
            async with async_get_clientsession(hass).ws_connect(ships.URL, compress=15) as ws:
                await ws.send_json(ships.subscription(key))
                msg = await ws.receive()
                if msg.type in (aiohttp.WSMsgType.TEXT, aiohttp.WSMsgType.BINARY):
                    data = json.loads(msg.data)
                    return 'ais_invalid_key' if isinstance(data, dict) and data.get('error') else None
                return 'ais_invalid_key'  # closed without a word: that is how a refused key looks
    except TimeoutError:
        LOGGER.info('aisstream.io answered too slowly to check the key; taking it')
        return None
    except (aiohttp.ClientError, ValueError):
        return 'ais_cannot_connect'
