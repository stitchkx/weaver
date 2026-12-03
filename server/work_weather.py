"""Fetch recent historical weather for an explicitly entered public location."""
import asyncio
import csv
from datetime import datetime, timedelta, timezone
import http.client
import io
import json
import math
from urllib.parse import urlencode

from aiohttp import web

HOST = 'archive-api.open-meteo.com'
FIELDS = ('weather_code', 'temperature_2m_min', 'temperature_2m_max', 'precipitation_sum')
MAX_RESPONSE = 48 * 1024


def read_weather(latitude, longitude, label):
    if (not isinstance(label, str) or not label.strip() or len(label) > 80 or not label.isprintable()
            or type(latitude) not in (float, int) or type(longitude) not in (float, int)
            or not -90 <= latitude <= 90 or not -180 <= longitude <= 180):
        raise ValueError('请输入地点名称和有效的经纬度。')
    today = datetime.now(timezone.utc).date()
    dates = [(today - timedelta(days=days)).isoformat() for days in (3, 2, 1)]
    query = urlencode(dict(latitude=latitude, longitude=longitude, start_date=dates[0], end_date=dates[-1],
                           timezone='GMT', daily=','.join(FIELDS)))
    path = '/v1/archive?' + query
    connection = http.client.HTTPSConnection(HOST, timeout=12)
    try:
        connection.request('GET', path, headers={'Accept': 'application/json', 'User-Agent': 'Weaver'})
        response = connection.getresponse()
        if response.status != 200:
            raise OSError('Weather service unavailable')
        raw = response.read(MAX_RESPONSE + 1)
    finally:
        connection.close()
    if len(raw) > MAX_RESPONSE:
        raise OSError('Weather response too large')
    try:
        values = json.loads(raw)['daily']
        if values['time'] != dates or any(len(values[key]) != len(dates) for key in FIELDS):
            raise ValueError()
        records = [[values[key][index] for key in FIELDS] for index in range(len(dates))]
        if any(value is not None and (type(value) not in (int, float) or not math.isfinite(value)) for row in records for value in row):
            raise ValueError()
        if not any(value is not None for row in records for value in row):
            raise ValueError()
    except (KeyError, TypeError, IndexError, ValueError, OverflowError) as exc:
        raise OSError('Weather data unavailable') from exc
    source = f'https://{HOST}{path}'
    out = io.StringIO(newline='')
    writer = csv.writer(out, lineterminator='\n')
    writer.writerow(('Date (UTC)', 'Location', 'WMO weather code', 'Low (°C)', 'High (°C)', 'Precipitation (mm)', 'Source'))
    for day, row in zip(dates, records):
        writer.writerow((day, label.strip(), *row, source))
    return dict(csv=out.getvalue(), source=source)


def register(app, mode, body, problem):
    async def weather(request):
        data = await body(request, ('workspace_id', 'latitude', 'longitude', 'location'))
        async with mode.lock:
            mode.selected(data['workspace_id'])
        try:
            result = await asyncio.to_thread(read_weather, data['latitude'], data['longitude'], data['location'])
        except ValueError as exc:
            raise problem(400, str(exc)) from None
        except (OSError, http.client.HTTPException):
            raise problem(502, '无法获取这三天的天气。请稍后重试。') from None
        async with mode.lock:
            mode.selected(data['workspace_id'])
        return web.json_response(result)

    app.router.add_post('/api/work/weather', weather)
