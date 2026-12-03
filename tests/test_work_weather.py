import csv
from datetime import datetime, timedelta, timezone
import io
import json
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from server.work_weather import FIELDS, HOST, read_weather


class WeatherTests(unittest.TestCase):
    def test_fetches_only_public_coordinates_and_preserves_missing_values(self):
        dates = [(datetime.now(timezone.utc).date() - timedelta(days=i)).isoformat() for i in (3, 2, 1)]
        daily = {'time': dates, **{key: [5, None, 2] for key in FIELDS}}
        with patch('server.work_weather.http.client.HTTPSConnection') as connect:
            conn = connect.return_value
            response = conn.getresponse.return_value
            response.status = 200
            response.read.return_value = json.dumps(dict(daily=daily)).encode()
            report = read_weather(52.52, 13.41, 'Berlin, Germany')
        connect.assert_called_once_with(HOST, timeout=12)
        verb, path = conn.request.call_args.args
        query = parse_qs(urlsplit(path).query)
        self.assertEqual(verb, 'GET')
        self.assertEqual(query['latitude'], ['52.52'])
        self.assertEqual(query['longitude'], ['13.41'])
        self.assertNotIn('Berlin', path)
        self.assertEqual(query['start_date'], [dates[0]])
        conn.close.assert_called_once()
        rows = list(csv.reader(io.StringIO(report['csv'])))
        self.assertEqual(rows[2], [dates[1], 'Berlin, Germany', '', '', '', '', report['source']])

    def test_rejects_invalid_coordinates_without_a_request(self):
        with patch('server.work_weather.http.client.HTTPSConnection') as connect:
            with self.assertRaises(ValueError):
                read_weather(91, 13, 'Berlin')
            connect.assert_not_called()

    def test_reports_upstream_error(self):
        with patch('server.work_weather.http.client.HTTPSConnection') as connect:
            connect.return_value.getresponse.return_value.status = 503
            with self.assertRaises(OSError):
                read_weather(52, 13, 'Berlin')
