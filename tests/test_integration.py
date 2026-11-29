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
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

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
    fakes.themes_loaded = False
    await start(hass, fakes, freezer, '2026-11-10 12:00')
    assert ir.async_get(hass).async_get_issue(DOMAIN, 'themes_not_loaded') is not None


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
    from pytest_homeassistant_custom_component.common import CLIENT_ID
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
    from pytest_homeassistant_custom_component.components.diagnostics import get_diagnostics_for_config_entry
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


async def fake_aisstream(handler):
    """A websocket server on localhost that stands in for aisstream.io; handler(ws, subscription) talks."""
    from aiohttp import web
    from aiohttp.test_utils import TestServer

    async def stream(request):
        ws = web.WebSocketResponse()
        await ws.prepare(request)
        await handler(ws, await ws.receive_json())
        return ws
    app = web.Application()
    app.router.add_get('/v0/stream', stream)
    server = TestServer(app, host='127.0.0.1')
    await server.start_server()
    return server, f'ws://127.0.0.1:{server.port}/v0/stream'


def ais(mmsi, kind, **body):
    return {'MessageType': kind, 'MetaData': {'MMSI': mmsi}, 'Message': {kind: {'UserID': mmsi, 'Valid': True, **body}}}


async def test_ais_feed(hass, monkeypatch, socket_enabled):
    """The feed subscribes to the harbour window, follows the reports and asks for a new picture when that changes."""
    import asyncio
    from custom_components.moin_hamburg import ais as ais_module, ships
    seen = []

    async def talk(ws, sub):
        seen.append(sub)
        await ws.send_json({'MessageType': 'SubscriptionConfirmation', 'Message': {'CompressionEnabled': True}})
        await ws.send_json(ais(1, 'ShipStaticData', Name='AIDAPRIMA', Type=60, Dimension={'A': 250, 'B': 50, 'C': 16, 'D': 16}))
        await ws.send_bytes(json.dumps(ais(1, 'PositionReport', Sog=0.1)).encode())   # aisstream.io sends binary frames
        async for _ in ws:
            pass
    server, url = await fake_aisstream(talk)
    monkeypatch.setattr(ships, 'URL', url)
    changed = asyncio.Event()

    async def on_change():
        changed.set()
    feed = ais_module.AisFeed(hass, 'secret-key', on_change)
    task = hass.async_create_background_task(feed.run(), 'test AIS')
    await asyncio.wait_for(changed.wait(), 10)
    assert seen == [ships.subscription('secret-key')]
    assert feed.shown() == {'cruise'} and feed.connected and feed.messages == 3
    assert feed.diagnostics()['big_ships'][0]['name'] == 'AIDAPRIMA'
    task.cancel()
    await server.close()


async def test_ais_key_check(hass, monkeypatch, socket_enabled):
    """Only a clear answer counts against a key; a service that is merely slow gets the benefit of the doubt."""
    import asyncio
    from custom_components.moin_hamburg import ais as ais_module, ships
    answers = []

    async def talk(ws, sub):
        answer = answers.pop(0)
        if answer == 'slow':
            await asyncio.sleep(1)
        elif answer != 'close':
            await ws.send_json(answer)
    server, url = await fake_aisstream(talk)
    monkeypatch.setattr(ships, 'URL', url)
    monkeypatch.setattr(ais_module, 'CHECK_TIMEOUT', .3)
    for answer, result in (({'MessageType': 'SubscriptionConfirmation', 'Message': {}}, None),
                           ({'error': 'Api Key Is Not Valid'}, 'ais_invalid_key'),
                           ('close', 'ais_invalid_key'),          # what aisstream.io does with a wrong key
                           ('slow', None)):
        answers.append(answer)
        assert await ais_module.async_check_key(hass, 'k') == result, answer
    await server.close()
    assert await ais_module.async_check_key(hass, 'k') == 'ais_cannot_connect'


async def test_ais_feed_that_gets_nothing(hass, monkeypatch, socket_enabled):
    """A refused key: after several attempts without a report a repair issue; the first report takes it away."""
    import asyncio
    from homeassistant.helpers import issue_registry as ir
    from custom_components.moin_hamburg import ais as ais_module, ships
    refuse = [True]

    async def talk(ws, sub):
        if not refuse[0]:
            await ws.send_json(ais(1, 'PositionReport', Sog=3))
            async for _ in ws:
                pass
    server, url = await fake_aisstream(talk)
    monkeypatch.setattr(ships, 'URL', url)
    monkeypatch.setattr(ais_module, 'RETRY_FIRST', 0)
    monkeypatch.setattr(ais_module, 'RETRY_MAX', 0)

    async def nothing():
        pass
    feed = ais_module.AisFeed(hass, 'revoked', nothing)
    task = hass.async_create_background_task(feed.run(), 'test AIS')
    registry = ir.async_get(hass)
    for _ in range(200):
        await asyncio.sleep(.01)
        if registry.async_get_issue(DOMAIN, 'ais_failing'):
            break
    assert registry.async_get_issue(DOMAIN, 'ais_failing') and feed.failures >= 5 and 'closed' in feed.last_error
    refuse[0] = False
    for _ in range(200):
        await asyncio.sleep(.01)
        if feed.messages:
            break
    assert feed.messages and feed.failures == 0 and not registry.async_get_issue(DOMAIN, 'ais_failing')
    task.cancel()
    await server.close()


async def test_ais_key_in_the_options(hass, fakes, freezer, monkeypatch, socket_enabled):
    """The key is checked once against aisstream.io; a refused key or no answer keeps the form open."""
    from custom_components.moin_hamburg import ships
    answers = []

    async def talk(ws, sub):
        await ws.send_json(answers.pop(0))
    server, url = await fake_aisstream(talk)
    monkeypatch.setattr(ships, 'URL', url)
    entry = await start(hass, fakes, freezer, '2027-05-01 12:00')

    async def options(**changes):
        result = await hass.config_entries.options.async_init(entry.entry_id)
        return await hass.config_entries.options.async_configure(
            result['flow_id'], {'weather': 'weather.home', 'keywords': {}, **changes})
    answers.append({'error': 'Api Key Is Not Valid'})
    assert (await options(ais_key='wrong'))['errors'] == {'ais_key': 'ais_invalid_key'}
    answers.append({'MessageType': 'SubscriptionConfirmation', 'Message': {'CompressionEnabled': True}})
    assert (await options(ais_key=' right '))['type'] is FlowResultType.CREATE_ENTRY
    assert entry.options['ais_key'] == 'right'
    await server.close()
    await hass.async_block_till_done()
    assert (await options(ais_key='right'))['type'] is FlowResultType.CREATE_ENTRY   # unchanged: not checked again
    await hass.async_block_till_done()
    assert (await options(ais_key='another'))['errors'] == {'ais_key': 'ais_cannot_connect'}
    assert (await options())['type'] is FlowResultType.CREATE_ENTRY and 'ais_key' not in entry.options
    await hass.async_block_till_done()


async def test_ships_in_the_picture(hass, fakes, freezer, monkeypatch, hass_client, hass_admin_user):
    """With a key the big ships go into the key; the diagnostics show the feed, never the key."""
    from homeassistant.setup import async_setup_component
    from pytest_homeassistant_custom_component.components.diagnostics import get_diagnostics_for_config_entry
    from custom_components.moin_hamburg import ais as ais_module

    async def no_connection(self):
        self.harbour.feed(ais(7, 'ShipStaticData', Type=71, Dimension={'A': 300, 'B': 66, 'C': 25, 'D': 26}), dt_util.utcnow())
        self.harbour.feed(ais(7, 'PositionReport', Sog=11), dt_util.utcnow())
    monkeypatch.setattr(ais_module.AisFeed, 'run', no_connection)
    assert await async_setup_component(hass, 'http', {})
    entry = await start(hass, fakes, freezer, '2027-05-01 12:00', options={'ais_key': 'secret-key'})
    await hass.async_block_till_done()
    freezer.tick(dt.timedelta(minutes=1))
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get(SKYLINE).state == 'day-clear.spring.wind-calm.ship-container'
    assert await async_setup_component(hass, 'diagnostics', {})
    client = await fresh_client(hass, hass_client, hass_admin_user)

    async def same_client():
        return client
    data = await get_diagnostics_for_config_entry(hass, same_client, entry)
    assert data['options']['ais_key'] == '**REDACTED**' and 'secret-key' not in str(data)
    assert data['ais']['shown'] == ['container'] and data['inputs']['ships'] == ['container']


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
