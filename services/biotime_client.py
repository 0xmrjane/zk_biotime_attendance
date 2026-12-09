"""HTTP boundary for the locally shipped ZKBio Time 9.0.6 transaction API."""
from datetime import datetime, timezone
from pytz import timezone as ZoneInfo
from urllib.parse import urljoin

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry


class BioTimeError(Exception):
    pass


def to_utc(value, source_timezone):
    parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if parsed.tzinfo is None:
        parsed = ZoneInfo(source_timezone).localize(parsed, is_dst=None)
    return parsed.astimezone(timezone.utc).replace(tzinfo=None)


class BioTimeClient:
    def __init__(self, url, username, password, source_timezone='Asia/Bangkok', session=None):
        self.url = url.rstrip('/') + '/'
        self.username, self.password = username, password
        self.source_timezone = source_timezone
        self.session = session or requests.Session()
        self.session.mount(self.url, HTTPAdapter(max_retries=Retry(
            total=3, backoff_factor=0.5, status_forcelist=[429, 500, 502, 503, 504],
            allowed_methods=['GET', 'POST'])))

    def _request(self, method, path, **kwargs):
        try:
            response = self.session.request(method, urljoin(self.url, path), timeout=20, allow_redirects=False, **kwargs)
            response.raise_for_status()
            if response.is_redirect:
                raise BioTimeError('Unexpected redirect')
            data = response.json()
            if not isinstance(data, dict):
                raise BioTimeError('Invalid response')
            return data
        except (requests.RequestException, ValueError) as exc:
            raise BioTimeError("API request failed") from exc

    def authenticate(self):
        data = self._request('POST', 'jwt-api-token-auth/',
                             json={'username': self.username, 'password': self.password})
        token = data.get('token')
        if not isinstance(token, str) or not token:
            raise BioTimeError('JWT authentication did not return a token')
        return token

    def transactions(self, start, end, token=None):
        token = token or self.authenticate()
        page = 1
        while True:
            data = self._request('GET', 'iclock/api/transactions/',
                                 headers={'Authorization': 'JWT ' + token},
                                 params={'start_time': start, 'end_time': end,
                                         'page': page, 'page_size': 200})
            if data.get('code', 0) != 0 or not isinstance(data.get('data'), list):
                raise BioTimeError('Invalid transaction response')
            for item in data['data']:
                yield item
            if not data.get('next'):
                break
            if page >= 1000 or not data['data']:
                raise BioTimeError('Invalid pagination')
            page += 1
