"""Big ships from AIS (Open Waters): which vessels count, and what the picture shows.

Runs with pytest or on its own: python3 tests/test_ships.py
"""
import datetime as dt
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / 'custom_components' / 'moin_hamburg')]
sys.dont_write_bytecode = True

import ships  # noqa: E402

NOON = dt.datetime(2027, 5, 1, 12, 0, tzinfo=dt.timezone.utc)
CREDITS = {'aishub': 'Open Waters AIS (https://openwaters.io/ais/). AISHub (https://www.aishub.net)',
           'station': 'Open Waters AIS (https://openwaters.io/ais/)'}


def vessel(mmsi, ship_type, length, sog, minutes_ago=1, name='SHIP', source='aishub', **more):
    seen = (NOON - dt.timedelta(minutes=minutes_ago)).strftime('%Y-%m-%dT%H:%M:%SZ')
    return {'type': 'Feature', 'id': mmsi, 'geometry': {'type': 'Point', 'coordinates': [9.96, 53.54]},
            'properties': {'kind': 'vessel', 'mmsi': mmsi, 'name': name, 'type': ship_type, 'length': length,
                           'sog': sog, 'seen': seen, 'source': source, **more}}


def harbour(*features):
    h = ships.Harbour()
    h.update({'type': 'FeatureCollection', 'features': list(features), 'attribution': CREDITS})
    return h


def test_cruise_ship_at_the_terminal():
    h = harbour(vessel(1, 60, 337, 0, name='AIDANOVA'))
    assert h.shown(NOON) == {'cruise'}
    assert h.shown(NOON + dt.timedelta(minutes=59)) == {'cruise'}        # sources pass on few reports of a moored ship
    assert h.shown(NOON + dt.timedelta(minutes=60)) == frozenset()
    assert harbour(vessel(1, 60, 337, 8)).shown(NOON) == frozenset()      # leaving
    assert harbour(vessel(1, 60, 60, 0)).shown(NOON) == frozenset()       # a harbour ferry
    assert harbour(vessel(1, 69, 136, 0)).shown(NOON) == frozenset()      # a small passenger ship


def test_container_ship_under_way():
    h = harbour(vessel(2, 71, 399, 9.5))
    assert h.shown(NOON) == {'container'} and h.shown(NOON + dt.timedelta(minutes=10)) == frozenset()
    assert harbour(vessel(2, 74, 369, 0)).shown(NOON) == frozenset()      # at the quay
    assert harbour(vessel(2, 79, 120, 9)).shown(NOON) == frozenset()      # a feeder
    assert harbour(vessel(2, 52, 300, 9)).shown(NOON) == frozenset()      # a tug, whatever it says


def test_unusable_vessels_and_answers():
    h = harbour(vessel(1, 60, 300, 0), vessel(2, 70, 400, 12), vessel(3, 60, 300, 102.3), vessel(4, None, 300, 0),
                vessel(5, 60, 0, 0), vessel(6, 60, 300, 0, seen='yesterday'),
                {'properties': {'kind': 'station', 'mmsi': 7}}, {'properties': {'mmsi': 'x'}}, 'junk', {})
    assert h.shown(NOON) == {'cruise', 'container'} and h.vessels[6].seen is None
    assert set(h.vessels) == {1, 2, 3, 4, 5, 6}
    for answer in (None, [], {'features': 'none'}, {'type': 'error'}):
        try:
            h.update(answer)
        except ValueError:
            continue
        raise AssertionError(f'{answer!r} accepted')
    assert len(h.vessels) == 6                                            # a bad answer keeps what was known


def test_odd_values_from_the_service():
    h = harbour(vessel(1, 60, 300, False), vessel(2, 60, 300, -3), vessel(3, True, 300, 0),
                vessel(4, 60, 300, 0, source=['aishub']), vessel(5, 60, 300, 0, source={'x': 1}))
    assert h.vessels[1].speed is None and h.vessels[2].speed is None and h.vessels[3].ship_type is None
    assert h.shown(NOON) == {'cruise'} and h.attribution == CREDITS['aishub']   # list and dict sources are left out
    h.update({'features': [vessel(6, 60, 300, 0)], 'attribution': {'aishub': None}})
    assert h.attribution == ''


def test_a_new_answer_replaces_the_old():
    h = harbour(vessel(1, 60, 300, 0))
    h.update({'features': [], 'attribution': CREDITS})
    assert h.vessels == {} and h.shown(NOON) == frozenset() and h.attribution == ''


def test_query_attribution_and_summary():
    south, west, north, east = ships.WINDOW
    assert south < 53.5446 < north and west < 9.9686 < east                # the Landungsbruecken
    assert ships.query() == {'bbox': '53.528,9.915,53.552,10.012'}
    h = harbour(vessel(1, 60, 337, 0, name='AIDANOVA'), vessel(5, 31, 30, 3, name='TUG', source='station:abc'),
                vessel(8, 70, 200, 0, source='station'))
    assert h.attribution == CREDITS['aishub']               # the station credit is already part of it
    assert harbour(vessel(5, 31, 30, 3, source='station:abc')).attribution == CREDITS['station']
    s = h.summary(NOON)
    assert s['vessels'] == 3 and s['shown'] == ['cruise'] and [b['name'] for b in s['big_ships']] == ['AIDANOVA', 'SHIP']


if __name__ == '__main__':
    tests = [(n, f) for n, f in sorted(globals().items()) if n.startswith('test_') and callable(f)]
    failed = 0
    for name, f in tests:
        try:
            f()
        except AssertionError as e:
            failed += 1
            print(f'FAIL {name}: {e}')
    print(f'{len(tests) - failed} of {len(tests)} tests passed')
    sys.exit(1 if failed else 0)
