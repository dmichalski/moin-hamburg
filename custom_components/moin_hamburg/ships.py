"""Ships in the harbour from AIS (Open Waters): which big ships the picture shows.

Pure Python, standard library only, no Home Assistant imports. The integration asks Open Waters every few minutes
for the vessels in the harbour window (one HTTP request, no key) and passes the answer, a GeoJSON feature
collection, to Harbour.update(); Harbour.shown() says what to draw: a cruise ship lying at a terminal and a big
container ship under way. Open Waters merges its sources (AISHub, volunteer receivers, until 2026 aisstream.io), so
every vessel comes with its name, type, length, speed and the time it was last heard.

The window covers the Elbe from the Altona cruise terminal past the Landungsbruecken and Steinwerder to the
HafenCity cruise centre. Nothing else is sent than this window and the name of the integration.
"""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass

URL = 'https://ais.openwaters.io/v1/vessels'
WINDOW = (53.528, 9.915, 53.552, 10.012)   # south, west, north, east
KINDS = ('cruise', 'container')

# AIS ship types: 60-69 passenger ships, 70-79 cargo ships. Ferries and barges are short, so length decides.
PASSENGER, CARGO = range(60, 70), range(70, 80)
CRUISE_LENGTH = 150        # m
CONTAINER_LENGTH = 250     # m
MOORED = .5                # knots and less: lying at the terminal
UNDER_WAY = 2              # knots and more
# A moored ship reports every three minutes, but the sources pass on only part of it; a cruise ship lies at the
# terminal for half a day and vanishes with its first report under way, so an hour without news still counts.
# Ships under way report every few seconds; the window is asked for every five minutes.
MOORED_FRESH = dt.timedelta(minutes=60)
UNDER_WAY_FRESH = dt.timedelta(minutes=10)


@dataclass(frozen=True)
class Vessel:
    mmsi: int
    name: str = ''
    ship_type: int | None = None
    length: int | None = None          # m, bow to stern
    speed: float | None = None         # knots over ground
    seen: dt.datetime | None = None    # last heard of


def query():
    """The query parameters for the window."""
    return {'bbox': ','.join(str(x) for x in WINDOW)}


class Harbour:
    def __init__(self):
        self.vessels: dict[int, Vessel] = {}
        self.attribution = ''

    def update(self, answer):
        """Take one answer from Open Waters; it replaces what was known. Anything unusable is left out."""
        if not isinstance(answer, dict) or not isinstance(answer.get('features'), list):
            raise ValueError('not a feature collection')
        vessels, sources = {}, set()
        for f in answer['features']:
            p = f.get('properties') if isinstance(f, dict) else None
            if not isinstance(p, dict) or p.get('kind', 'vessel') != 'vessel':
                continue
            mmsi = _int(p.get('mmsi'))
            if not mmsi:
                continue
            speed = _float(p.get('sog'))
            vessels[mmsi] = Vessel(mmsi, str(p.get('name') or '').strip(), _int(p.get('type')),
                                   _int(p.get('length')) or None,
                                   speed if speed is not None and 0 <= speed < 102.3 else None,  # 102.3: not available
                                   _time(p.get('seen')))
            if isinstance(p.get('source'), str):
                sources.add(p['source'])
        self.vessels = vessels
        # Credit every source as Open Waters names it: 'station:<id>' and 'udp:<id>' fall under 'station' and 'udp';
        # a credit that another one already contains ("Open Waters AIS" before "... AISHub") is left out.
        credits = answer.get('attribution') if isinstance(answer.get('attribution'), dict) else {}
        used = {c for c in (credits.get(s, credits.get(s.split(':')[0])) for s in sources) if isinstance(c, str) and c}
        self.attribution = ' · '.join(sorted(c for c in used if not any(o != c and o.startswith(c) for o in used)))

    def shown(self, now):
        """The big ships to draw, as a frozenset of KINDS."""
        out = set()
        for v in self.vessels.values():
            if v.seen is None or v.speed is None or v.length is None or v.ship_type is None:
                continue
            age = now - v.seen
            if v.ship_type in PASSENGER and v.length >= CRUISE_LENGTH and v.speed <= MOORED and age <= MOORED_FRESH:
                out.add('cruise')
            if v.ship_type in CARGO and v.length >= CONTAINER_LENGTH and v.speed >= UNDER_WAY and age <= UNDER_WAY_FRESH:
                out.add('container')
        return frozenset(out)

    def summary(self, now):
        """For the diagnostics: ship names are public AIS data, but only the big ones are listed."""
        big = [v for v in self.vessels.values() if (v.length or 0) >= CRUISE_LENGTH]
        return {'vessels': len(self.vessels), 'shown': sorted(self.shown(now)), 'attribution': self.attribution,
                'big_ships': [{'name': v.name, 'type': v.ship_type, 'length': v.length, 'speed': v.speed,
                               'seen': v.seen.isoformat() if v.seen else None} for v in big]}


def _int(value):
    if isinstance(value, bool):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _float(value):
    if isinstance(value, bool):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _time(value):
    try:
        t = dt.datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    except ValueError:
        return None
    return t if t.tzinfo else None
