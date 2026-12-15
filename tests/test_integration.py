"""The integration in Home Assistant: setup, entities, files on disk, theme, options, removal."""
import datetime as dt
import json
import pathlib
import re

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from homeassistant.util import dt as dt_util
from pytest_homeassistant.common import MockConfigEntry, async_fire_time_changed

from conftest import hourly
from custom_components.moin_hamburg import files
from custom_components.moin_hamburg.const import DOMAIN

TZ = 'Europe/Berlin'
OPTIONS = {'weather': 'weather.home', 'warnings': [], 'event_calendars': ['calendar.events'],
           'bin_calendars': ['calendar.bins'], 'default_theme': False}
SKYLINE, SPECIAL_DAY = 'sensor.moin_hamburg_skyline', 'sensor.moin_hamburg_special_day'
GREETING, SUMMARY = 'sensor.moin_hamburg_greeting', 'sensor.moin_hamburg_summary'
ANIMATED = 'switch.moin_hamburg_animated'


def local(text):
    return dt.datetime.fromisoformat(text).replace(tzinfo=dt_util.get_time_zone(TZ))


async def start(hass, fakes, freezer, when, *, condition='sunny', attributes=None, options=None, setup=True):
    await hass.config.async_set_time_zone(TZ)
    now = local(when)
    freezer.move_to(now)
    hass.states.async_set('weather.home', condition, {
        'temperature': 10, 'temperature_unit': '°C', 'wind_speed_unit': 'km/h', 'wind_gust_speed': 20,
        'wind_bearing': 270, **(attributes or {})})
    if not fakes.forecast:
        fakes.forecast = hourly(now, [condition] * 12)
    fakes.calendars.setdefault('calendar.events', [])
    fakes.calendars.setdefault('calendar.bins', [])
    entry = MockConfigEntry(domain=DOMAIN, title='Moin Hamburg', data={}, options={**OPTIONS, **(options or {})})
    entry.add_to_hass(hass)
    if setup:
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    return entry


def config(hass, *parts):
    return pathlib.Path(hass.config.path(*parts))


async def test_setup_draws_and_writes_the_theme(hass, fakes, freezer):
    fakes.calendars['calendar.events'] = [(local('2026-12-24 00:00'), local('2026-12-25 00:00'), 'Geburtstag Kim')]
    entry = await start(hass, fakes, freezer, '2026-12-24 12:00')
    assert entry.state is ConfigEntryState.LOADED

    sky = hass.states.get(SKYLINE)
    key = sky.state
    assert key == 'day-clear.winter.wind-calm.event-birthday'
    assert sky.attributes['scene'] == 'day-clear' and sky.attributes['special_day'] == 'birthday'
    image, still = sky.attributes['image'], sky.attributes['still_image']
    assert re.fullmatch(r'/moin_hamburg/[0-9a-f]{32}\.svg\?v=[0-9a-f]{12}', image), image
    assert still.startswith(image.split('.svg')[0] + '-still.svg?v='), still
    day = hass.states.get(SPECIAL_DAY)
    assert day.state == 'birthday'
    assert day.attributes['all'] == ['birthday', 'christmas'] and day.attributes['name'] == 'Kim'
    greeting = hass.states.get(GREETING)
    assert (greeting.state, greeting.attributes['wish']) == ('Good afternoon', 'Happy birthday, Kim!')
    assert hass.states.get(SUMMARY).state == '10° · Fair, up to 10°'
    assert hass.states.get(ANIMATED).state == 'on'

    folder = config(hass, 'www', 'moin_hamburg')
    assert (folder / image.split('/')[-1].split('?')[0]).read_text().startswith('<svg')
    assert (folder / still.split('/')[-1].split('?')[0]).exists()
    assert not any('birthday' in p.name for p in folder.iterdir())
    theme = config(hass, 'themes', 'moin-hamburg.yaml').read_text()
    assert theme.startswith('# Moin Hamburg') and 'moin-hamburg:\n' in theme and 'moin-hamburg-still:\n' in theme
    assert sky.attributes['image'] in theme and sky.attributes['still_image'] in theme
    assert fakes.reloads == 1 and not fakes.default_theme
    assert ir.async_get(hass).async_get_issue(DOMAIN, 'themes_not_loaded') is None


async def test_units_bearing_and_dwd_warnings(hass, fakes, freezer):
    now = local('2026-11-10 12:00')
    fakes.forecast = hourly(now, ['cloudy'] * 12, temperature=50, gust=12)
    hass.states.async_set('sensor.dwd_level', '2', {'warning_count': 1, 'warning_1_name': 'STURMBÖEN',
                                                    'warning_1_headline': 'Amtliche WARNUNG vor STURMBÖEN'})
    await start(hass, fakes, freezer, '2026-11-10 12:00', condition='cloudy', options={'warnings': ['sensor.dwd_level']},
                attributes={'temperature': 50, 'temperature_unit': '°F', 'wind_speed_unit': 'm/s', 'wind_gust_speed': 12,
                            'wind_bearing': 'E'})
    assert hass.states.get(SKYLINE).state == 'day-cloudy.autumn.wind-windy-east.warning-storm-gusts'
    assert hass.states.get(SKYLINE).attributes['gust'] == 43
    assert hass.states.get(SUMMARY).state == '10° · Cloudy, up to 10°'


async def test_nina_headline_attribute_or_sensor(hass, fakes, freezer):
    registry = er.async_get(hass)
    old = registry.async_get_or_create('binary_sensor', 'nina', '020000000000-1', suggested_object_id='warning_1').entity_id
    new = registry.async_get_or_create('binary_sensor', 'nina', '020000000000-2', suggested_object_id='warning_2').entity_id
    headline = registry.async_get_or_create('sensor', 'nina', '020000000000-2-headline',
                                            suggested_object_id='warning_2_headline').entity_id
    hass.states.async_set(old, 'off')
    hass.states.async_set(new, 'on', {'id': 'x'})  # Home Assistant 2026.11: no headline attribute any more
    hass.states.async_set(headline, 'Amtliche UNWETTERWARNUNG vor ORKANBÖEN')
    await start(hass, fakes, freezer, '2026-11-10 12:00', options={'warnings': [old, new]})
    assert hass.states.get(SKYLINE).attributes['warning'] == 'hurricane'

    # a warning before 2026.11, with the headline on the binary sensor: the newer state wins
    hass.states.async_set(old, 'on', {'headline': 'Amtliche WARNUNG vor STURMFLUT'})
    hass.states.async_set(new, 'off')
    await hass.async_block_till_done()
    freezer.tick(dt.timedelta(seconds=15))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    sky = hass.states.get(SKYLINE)
    assert sky.attributes['warning'] == 'storm-surge' and 'storm-surge' in sky.attributes['extremes']


async def test_animated_switch(hass, fakes, freezer):
    await start(hass, fakes, freezer, '2026-11-10 12:00')
    sky = hass.states.get(SKYLINE)
    animated, still = sky.attributes['image'], sky.attributes['still_image']
    theme_file = config(hass, 'themes', 'moin-hamburg.yaml')

    def theme_image(name):
        block = theme_file.read_text().split(f'\n{name}:\n')[1]
        return block.split('url("')[1].split('")')[0]

    assert (theme_image('moin-hamburg'), theme_image('moin-hamburg-still')) == (animated, still)
    await hass.services.async_call('switch', 'turn_off', {'entity_id': ANIMATED}, blocking=True)
    await hass.async_block_till_done()
    assert hass.states.get(ANIMATED).state == 'off'
    assert (theme_image('moin-hamburg'), theme_image('moin-hamburg-still')) == (still, still)
    await hass.services.async_call('switch', 'turn_on', {'entity_id': ANIMATED}, blocking=True)
    await hass.async_block_till_done()
    assert theme_image('moin-hamburg') == animated and fakes.reloads == 3


async def test_quarter_hours_and_new_years_eve(hass, fakes, freezer):
    await start(hass, fakes, freezer, '2026-12-31 17:50')
    assert hass.states.get(SPECIAL_DAY).state == 'none'
    freezer.move_to(local('2026-12-31 18:00:10'))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    freezer.tick(dt.timedelta(seconds=15))  # past the debounce
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert hass.states.get(SPECIAL_DAY).state == 'new-years-eve'
    assert hass.states.get(GREETING).attributes['wish'] == 'Happy New Year’s Eve!'
    assert fakes.reloads == 2


async def test_bin_day_and_a_broken_calendar(hass, fakes, freezer):
    fakes.calendars['calendar.bins'] = [(local('2026-10-16 08:00'), local('2026-10-16 09:00'), 'Restmüll')]
    await start(hass, fakes, freezer, '2026-10-16 07:00',
                options={'event_calendars': ['calendar.gone', 'calendar.events']})
    assert hass.states.get(SPECIAL_DAY).state == 'bin-day'


async def test_german(hass, fakes, freezer):
    hass.config.language = 'de'
    await start(hass, fakes, freezer, '2026-11-10 08:00')
    assert hass.states.get(GREETING).state == 'Guten Morgen'


async def test_hamburger_schnack(hass, fakes, freezer):
    hass.config.language = 'de'
    await start(hass, fakes, freezer, '2026-11-10 08:00', options={'schnack': True})
    assert hass.states.get(GREETING).state == 'Moin'
    assert hass.states.get(SUMMARY).state == '10° · Kaiserwetter, bis 10°'


async def test_themes_not_loaded(hass, fakes, freezer):
    """The repair issue leads to the integration: it is linked to the config entry and goes with it."""
    fakes.themes_loaded = False
    entry = await start(hass, fakes, freezer, '2026-11-10 12:00')
    issue = ir.async_get(hass).async_get_issue(DOMAIN, 'themes_not_loaded')
    assert issue is not None and issue.config_entry_id == entry.entry_id
    assert await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert ir.async_get(hass).async_get_issue(DOMAIN, 'themes_not_loaded') is None


async def test_issues_before_2026_11(hass, fakes, freezer, monkeypatch):
    """Home Assistant 2026.9 and 2026.10 cannot link an issue to an entry: it is raised without the link."""
    from custom_components.moin_hamburg import issues
    monkeypatch.setattr(issues, 'LINKS_ENTRIES', False)
    fakes.themes_loaded = False
    await start(hass, fakes, freezer, '2026-11-10 12:00')
    issue = ir.async_get(hass).async_get_issue(DOMAIN, 'themes_not_loaded')
    assert issue is not None and issue.config_entry_id is None


async def test_default_theme(hass, fakes, freezer):
    await start(hass, fakes, freezer, '2026-11-10 12:00', options={'default_theme': True})
    assert fakes.default_theme == [{'name': 'moin-hamburg', 'name_dark': 'moin-hamburg'}]


async def test_brand_icon(hass, hass_client):
    """Home Assistant serves the icon from brand/; the logo and the dark variants fall back to it."""
    from homeassistant.setup import async_setup_component
    assert await async_setup_component(hass, 'brands', {})
    client = await hass_client()
    brand = pathlib.Path(__file__).resolve().parent.parent / 'custom_components' / DOMAIN / 'brand'
    for image, file in (('icon.png', 'icon.png'), ('icon@2x.png', 'icon@2x.png'), ('logo.png', 'icon.png'),
                        ('dark_icon.png', 'icon.png'), ('dark_icon@2x.png', 'icon@2x.png')):
        response = await client.get(f'/api/brands/integration/{DOMAIN}/{image}')
        assert response.status == 200, image
        assert await response.read() == (brand / file).read_bytes(), image


async def test_weather_unavailable(hass, fakes, freezer):
    entry = await start(hass, fakes, freezer, '2026-11-10 12:00', setup=False)
    hass.states.async_set('weather.home', 'unavailable')
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.SETUP_RETRY


async def test_remove(hass, fakes, freezer):
    entry = await start(hass, fakes, freezer, '2026-11-10 12:00')
    assert config(hass, 'themes', 'moin-hamburg.yaml').exists()
    await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert not config(hass, 'themes', 'moin-hamburg.yaml').exists()
    assert not config(hass, 'www', 'moin_hamburg').exists()
    assert fakes.reloads == 2


def test_old_images_are_pruned(tmp_path, monkeypatch):
    monkeypatch.setattr(files, 'KEEP_IMAGES', 2)
    f = files.Files(tmp_path / 'img', tmp_path / 'themes' / 'moin-hamburg.yaml', secret='s1')
    f.prepare()
    (tmp_path / 'img' / 'day-clear.winter.wind-calm.svg').write_text('<svg/>')   # named by an older version
    for key in ('day-clear.spring.wind-calm', 'day-clear.summer.wind-calm', 'day-clear.autumn.wind-calm'):
        f.write(key, 'day-clear', True)
    keep = ('day-clear.autumn.wind-calm', 'day-clear.summer.wind-calm')
    assert sorted(p.name for p in (tmp_path / 'img').iterdir()) == sorted(
        f.image_name(k, s) for k in keep for s in ('', '-still'))


def test_image_names_hide_the_key():
    a = files.Files('img', 'theme.yaml', secret='s1')
    b = files.Files('img', 'theme.yaml', secret='s2')
    key = 'day-clear.winter.wind-calm.event-birthday'
    assert a.image_name(key) != b.image_name(key) and 'birthday' not in a.image_name(key)
    assert a.image_name(key) == files.Files('img', 'theme.yaml', secret='s1').image_name(key)
    with pytest.raises(ValueError):
        files.Files('img', 'theme.yaml').image_name(key)


async def test_image_names_survive_a_restart(hass, fakes, freezer):
    entry = await start(hass, fakes, freezer, '2026-12-10 12:00')
    image = hass.states.get(SKYLINE).attributes['image']
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get(SKYLINE).attributes['image'] == image


async def test_water_level_from_the_gauge(hass, fakes, freezer):
    """The gauge Hamburg St. Pauli: the tide in the key, a storm surge above 861 cm, metres converted."""
    hass.states.async_set('sensor.st_pauli_water_level', '420', {'unit_of_measurement': 'cm'})
    entry = await start(hass, fakes, freezer, '2027-01-12 12:00', options={'water_level': 'sensor.st_pauli_water_level'})
    s = hass.states.get(SKYLINE)
    assert s.state == 'day-clear.winter.wind-calm.tide-1' and s.attributes['tide'] == 1
    hass.states.async_set('sensor.st_pauli_water_level', '8.7', {'unit_of_measurement': 'm'})
    freezer.move_to(local('2027-01-12 12:15:10'))   # read at the next quarter hour, not on its own change
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    freezer.tick(dt.timedelta(seconds=15))  # past the debounce
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    s = hass.states.get(SKYLINE)
    assert s.state == 'day-clear.winter.wind-calm.tide-4.storm-surge' and s.attributes['extremes'] == ['storm-surge']
    await hass.config_entries.async_unload(entry.entry_id)


async def test_only_the_st_pauli_gauge(hass, fakes, freezer):
    """Another PEGELONLINE gauge is refused; a sensor of another kind is taken as it is."""
    await hass.config.async_set_time_zone(TZ)
    freezer.move_to(local('2027-01-12 12:00'))
    hass.states.async_set('weather.home', 'sunny', {'temperature': 4})
    fakes.forecast = hourly(local('2027-01-12 12:00'), ['sunny'] * 12)
    registry = er.async_get(hass)
    cuxhaven = registry.async_get_or_create('sensor', 'pegel_online', 'cuxhaven-uuid_water_level').entity_id
    pauli = registry.async_get_or_create(
        'sensor', 'pegel_online', 'd488c5cc-4de9-4631-8ce1-0db0e700b546_water_level').entity_id
    result = await hass.config_entries.flow.async_init(DOMAIN, context={'source': 'user'})
    result = await hass.config_entries.flow.async_configure(
        result['flow_id'], {'weather': 'weather.home', 'water_level': cuxhaven})
    assert result['type'] is FlowResultType.FORM and result['errors'] == {'water_level': 'not_st_pauli'}
    result = await hass.config_entries.flow.async_configure(
        result['flow_id'], {'weather': 'weather.home', 'water_level': pauli})
    assert result['type'] is FlowResultType.CREATE_ENTRY and result['result'].options['water_level'] == pauli
    entry = result['result']
    await hass.async_block_till_done()
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result['flow_id'], {'weather': 'weather.home', 'water_level': cuxhaven, 'keywords': {}})
    assert result['errors'] == {'water_level': 'not_st_pauli'}
    result = await hass.config_entries.options.async_configure(
        result['flow_id'], {'weather': 'weather.home', 'keywords': {}})
    assert result['type'] is FlowResultType.CREATE_ENTRY and 'water_level' not in entry.options
    await hass.async_block_till_done()


async def fresh_client(hass, hass_client, user):
    """A client with a token from after the clock was moved; the fixture's own has expired by then."""
    from pytest_homeassistant.common import CLIENT_ID
    refresh = await hass.auth.async_create_refresh_token(user, CLIENT_ID)
    return await hass_client(hass.auth.async_create_access_token(refresh))


async def test_image_entity(hass, fakes, freezer, hass_client, hass_admin_user):
    """The picture behind the login: animated while the switch is on, else the still one."""
    from homeassistant.setup import async_setup_component
    assert await async_setup_component(hass, 'http', {})
    await start(hass, fakes, freezer, '2026-12-10 12:00')
    client = await fresh_client(hass, hass_client, hass_admin_user)
    skyline = hass.states.get(SKYLINE).attributes
    response = await client.get('/api/image_proxy/image.moin_hamburg_skyline')
    assert response.status == 200 and response.content_type == 'image/svg+xml'
    assert await response.read() == image_file(hass, skyline['image']).read_bytes()
    before = hass.states.get('image.moin_hamburg_skyline').state
    freezer.tick(dt.timedelta(seconds=5))
    await hass.services.async_call('switch', 'turn_off', {'entity_id': ANIMATED}, blocking=True)
    await hass.async_block_till_done()
    assert hass.states.get('image.moin_hamburg_skyline').state != before    # last updated moved on
    response = await client.get('/api/image_proxy/image.moin_hamburg_skyline')
    still = await response.read()
    assert still == image_file(hass, skyline['still_image']).read_bytes()
    assert still != image_file(hass, skyline['image']).read_bytes()


def image_file(hass, url):
    return config(hass, 'www', 'moin_hamburg', url.split('?')[0].rsplit('/', 1)[-1])


async def test_diagnostics(hass, fakes, freezer, hass_client, hass_admin_user):
    """Enough to understand a bug report; no names, no secret, no image URLs."""
    from pytest_homeassistant.components.diagnostics import get_diagnostics_for_config_entry
    from homeassistant.setup import async_setup_component
    assert await async_setup_component(hass, 'http', {})
    fakes.calendars['calendar.events'] = [(local('2026-12-24 00:00'), local('2026-12-25 00:00'), 'Geburtstag Kim'),
                                          (local('2026-12-24 00:00'), local('2026-12-25 00:00'), 'Zahnarzt')]
    hass.states.async_set('sensor.st_pauli_water_level', '420', {'unit_of_measurement': 'cm'})
    entry = await start(hass, fakes, freezer, '2026-12-24 12:00', options={'water_level': 'sensor.st_pauli_water_level'})
    assert await async_setup_component(hass, 'diagnostics', {})   # before the client freezes the routes
    client = await fresh_client(hass, hass_client, hass_admin_user)

    async def same_client():
        return client
    data = await get_diagnostics_for_config_entry(hass, same_client, entry)
    assert data['state']['key'] == 'day-clear.winter.wind-calm.tide-1.event-birthday'
    assert data['state']['name'] == '**REDACTED**' and data['state']['wish'] == '**REDACTED**'
    assert data['inputs']['events'] == ['birthday', None] and data['inputs']['water_level'] == 420
    assert data['memory']['tide'] == 1 and data['options']['water_level'] == 'sensor.st_pauli_water_level'
    assert data['themes'] == {'loaded': True, 'default': 'default'} and data['version']
    text = str(data)
    secret = entry.runtime_data.files.secret
    assert 'Kim' not in text and 'Zahnarzt' not in text and secret not in text and '/moin_hamburg/' not in text


async def fake_openwaters(handler):
    """An HTTP server on localhost that stands in for Open Waters; handler(request) answers /v1/vessels."""
    from aiohttp import web
    from aiohttp.test_utils import TestServer
    app = web.Application()
    app.router.add_get('/v1/vessels', handler)
    server = TestServer(app, host='127.0.0.1')
    await server.start_server()
    return server, f'http://127.0.0.1:{server.port}/v1/vessels'


def vessels(*features):
    return {'type': 'FeatureCollection', 'features': list(features),
            'attribution': {'aishub': 'Open Waters AIS (https://openwaters.io/ais/). AISHub (https://www.aishub.net)'}}


def vessel(mmsi, ship_type, length, sog, name='SHIP'):
    return {'type': 'Feature', 'properties': {'kind': 'vessel', 'mmsi': mmsi, 'name': name, 'type': ship_type,
                                              'length': length, 'sog': sog, 'source': 'aishub',
                                              'seen': dt_util.utcnow().strftime('%Y-%m-%dT%H:%M:%SZ')}}


async def test_ship_watch(hass, monkeypatch, socket_enabled):
    """One request for the harbour window, naming the integration; a change of ships asks for a new picture."""
    from aiohttp import web
    from custom_components.moin_hamburg import ais as ais_module, ships
    asked = []

    async def answer(request):
        asked.append((dict(request.query), request.headers.get('User-Agent')))
        return web.json_response(vessels(vessel(1, 60, 337, 0, 'AIDANOVA'), vessel(2, 31, 30, 4, 'TUG')))
    server, url = await fake_openwaters(answer)
    monkeypatch.setattr(ships, 'URL', url)
    changes = []

    async def on_change():
        changes.append(watch.shown())
    watch = ais_module.ShipWatch(hass, on_change)
    watch.version = '1.1.0'
    await watch.poll()
    await watch.poll()
    assert asked[0] == ({'bbox': '53.528,9.915,53.552,10.012'},
                        'MoinHamburg/1.1.0 (+https://github.com/dmichalski/moin-hamburg)')
    assert changes == [{'cruise'}]                                       # the second answer changed nothing
    assert watch.attribution == 'Open Waters AIS (https://openwaters.io/ais/). AISHub (https://www.aishub.net)'
    d = watch.diagnostics()
    assert d['shown'] == ['cruise'] and d['failures'] == 0 and [b['name'] for b in d['big_ships']] == ['AIDANOVA']
    await server.close()


async def test_ship_watch_without_answers(hass, monkeypatch, socket_enabled):
    """Five failed requests in a row bring a repair issue; the next good answer takes it away."""
    from aiohttp import web
    from homeassistant.helpers import issue_registry as ir
    from custom_components.moin_hamburg import ais as ais_module, ships
    status = [503]

    async def answer(request):
        if status[0] != 200:
            return web.Response(status=status[0], text='down for maintenance')
        return web.json_response(vessels())
    server, url = await fake_openwaters(answer)
    monkeypatch.setattr(ships, 'URL', url)

    async def nothing():
        pass
    entry = MockConfigEntry(domain=DOMAIN, title='Moin Hamburg', data={}, options={})
    entry.add_to_hass(hass)
    watch = ais_module.ShipWatch(hass, nothing, entry.entry_id)
    registry = ir.async_get(hass)
    for _ in range(4):
        await watch.poll()
    assert not registry.async_get_issue(DOMAIN, 'ais_failing')
    await watch.poll()
    assert registry.async_get_issue(DOMAIN, 'ais_failing') and watch.failures == 5 and '503' in watch.last_error
    assert registry.async_get_issue(DOMAIN, 'ais_failing').config_entry_id == entry.entry_id
    status[0] = 200
    await watch.poll()
    assert not registry.async_get_issue(DOMAIN, 'ais_failing') and watch.failures == 0 and watch.last_error is None
    await server.close()
    await watch.poll()                                                   # nobody there: one more failure, no crash
    assert watch.failures == 1


async def test_ships_option_and_the_key_of_1_0(hass, fakes, freezer, monkeypatch):
    """The ships are a switch now; an aisstream.io key from 1.0 means it is on, and goes with the next save."""
    from custom_components.moin_hamburg import ais as ais_module

    async def no_request(self, _now=None):
        pass
    monkeypatch.setattr(ais_module.ShipWatch, 'poll', no_request)
    entry = await start(hass, fakes, freezer, '2027-05-01 12:00', options={'ais_key': 'from-1.0'})
    assert entry.runtime_data.ships is not None
    result = await hass.config_entries.options.async_init(entry.entry_id)
    suggested = {str(k): (k.description or {}).get('suggested_value') for k in result['data_schema'].schema}
    assert suggested['ships'] is True and 'ais_key' not in suggested
    result = await hass.config_entries.options.async_configure(
        result['flow_id'], {'weather': 'weather.home', 'keywords': {}, 'ships': False})
    assert result['type'] is FlowResultType.CREATE_ENTRY
    assert entry.options['ships'] is False and 'ais_key' not in entry.options
    await hass.async_block_till_done()
    assert entry.runtime_data.ships is None


async def test_ships_in_the_picture(hass, fakes, freezer, monkeypatch, hass_client, hass_admin_user):
    """With the ships on, they go into the key and the picture credits its sources; the diagnostics show them."""
    from homeassistant.setup import async_setup_component
    from pytest_homeassistant.components.diagnostics import get_diagnostics_for_config_entry
    from custom_components.moin_hamburg import ais as ais_module

    async def answer_from_memory(self, _now=None):
        self.harbour.update(vessels(vessel(7, 71, 366, 11, 'MSC ALESSIA')))
    monkeypatch.setattr(ais_module.ShipWatch, 'poll', answer_from_memory)
    assert await async_setup_component(hass, 'http', {})
    entry = await start(hass, fakes, freezer, '2027-05-01 12:00', options={'ships': True})
    await hass.async_block_till_done()
    freezer.tick(dt.timedelta(minutes=1))
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    skyline = hass.states.get(SKYLINE)
    assert skyline.state == 'day-clear.spring.wind-calm.ship-container'
    credit = 'Open Waters AIS (https://openwaters.io/ais/). AISHub (https://www.aishub.net)'
    assert skyline.attributes['attribution'] == credit
    assert hass.states.get('image.moin_hamburg_skyline').attributes['attribution'] == credit
    assert 'attribution' not in hass.states.get(GREETING).attributes
    manifest = pathlib.Path(__file__).resolve().parent.parent / 'custom_components' / DOMAIN / 'manifest.json'
    assert entry.runtime_data.ships.version == json.loads(manifest.read_text())['version']
    assert await async_setup_component(hass, 'diagnostics', {})
    client = await fresh_client(hass, hass_client, hass_admin_user)

    async def same_client():
        return client
    data = await get_diagnostics_for_config_entry(hass, same_client, entry)
    assert data['ships']['shown'] == ['container'] and data['inputs']['ships'] == ['container']
    assert data['options']['ships'] is True


async def test_calendar_window_in_the_repeated_hour(hass, fakes, freezer):
    """At 02:15 the second time in the autumn night the calendar window still runs forwards."""
    fakes.calendars['calendar.events'] = [(local('2026-10-25 00:00'), local('2026-10-26 00:00'), 'Geburtstag Kim')]
    await start(hass, fakes, freezer, '2026-10-25 01:00')
    freezer.move_to(dt.datetime(2026, 10, 25, 1, 15, 10, tzinfo=dt.timezone.utc))   # 02:15:10 CET, after the change
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    freezer.tick(dt.timedelta(seconds=15))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert all(b.astimezone(dt.timezone.utc) > a.astimezone(dt.timezone.utc) for a, b in fakes.windows)
    assert hass.states.get(SPECIAL_DAY).state == 'birthday'


async def test_animation_switch_survives_a_quick_reload(hass, fakes, freezer):
    """The memory is written on unload; the delayed save would otherwise be lost."""
    entry = await start(hass, fakes, freezer, '2026-12-10 12:00')
    await hass.services.async_call('switch', 'turn_off', {'entity_id': ANIMATED}, blocking=True)
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get(ANIMATED).state == 'off'


async def test_ship_watch_after_a_failure(hass, monkeypatch, socket_enabled):
    """A ship that aged out of the picture while the service failed comes back with the next good answer."""
    from aiohttp import web
    from custom_components.moin_hamburg import ais as ais_module, ships
    status = [200]

    async def answer(request):
        if status[0] != 200:
            return web.Response(status=503)
        return web.json_response(vessels(vessel(1, 60, 337, 0)))
    server, url = await fake_openwaters(answer)
    monkeypatch.setattr(ships, 'URL', url)
    changes = []

    async def on_change():
        changes.append(watch.shown())
    watch = ais_module.ShipWatch(hass, on_change)
    await watch.poll()
    watch.harbour.vessels.clear()                                        # the ship aged out meanwhile
    status[0] = 503
    await watch.poll()
    status[0] = 200
    await watch.poll()
    assert changes == [{'cruise'}, {'cruise'}]
    watch.stopped = True
    await watch.poll()                                                   # after unload: nothing happens
    assert len(changes) == 2
    await server.close()


async def test_config_and_options_flow(hass, fakes, freezer):
    await hass.config.async_set_time_zone(TZ)
    freezer.move_to(local('2026-12-10 12:00'))
    hass.states.async_set('weather.home', 'sunny', {'temperature': 4})
    fakes.forecast = hourly(local('2026-12-10 12:00'), ['sunny'] * 12)
    result = await hass.config_entries.flow.async_init(DOMAIN, context={'source': 'user'})
    assert result['type'] is FlowResultType.FORM
    result = await hass.config_entries.flow.async_configure(result['flow_id'], {'weather': 'weather.home'})
    assert result['type'] is FlowResultType.CREATE_ENTRY
    entry = result['result']
    assert entry.options == {'weather': 'weather.home', 'warnings': [], 'event_calendars': [], 'bin_calendars': [],
                             'default_theme': False}
    await hass.async_block_till_done()
    assert hass.states.get(SPECIAL_DAY).state == 'advent'

    again = await hass.config_entries.flow.async_init(DOMAIN, context={'source': 'user'})
    assert again['type'] is FlowResultType.ABORT and again['reason'] == 'single_instance_allowed'

    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result['type'] is FlowResultType.FORM
    result = await hass.config_entries.options.async_configure(result['flow_id'], {
        'weather': 'weather.home', 'keywords': {'dom': ' Jahrmarkt,, Kirmes '}, 'disabled_days': ['advent']})
    assert result['type'] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert entry.options['keywords']['dom'] == 'Jahrmarkt, Kirmes'
    assert entry.options['keywords']['birthday'] == ''
    assert entry.options['disabled_days'] == ['advent']
    assert hass.states.get(SPECIAL_DAY).state == 'none'  # reloaded with the new options
