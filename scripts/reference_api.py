"""
Read-only client for the live reference ERP (Frappe/ERPNext).

Used by the parity audit to check the Django app against the *actual* reference
server rather than the extracted `reference_erp_spec/` markdown, which has been
shown to drift (Job Card Creation: 119 fields live vs 109 in the spec).

READ-ONLY BY CONSTRUCTION. Every request goes through `_get()`, which issues GET
only. There is deliberately no POST/PUT/DELETE helper: this talks to the
client's production reference server, and the audit has no business writing to
it. `login` is the sole exception (Frappe requires a POST to authenticate) and
creates a session only.

Credentials come from .env: REFERENCE_ERP_URL / _USER / _PASSWORD.
Nothing here prints or logs the password.

Usage:
    from scripts.reference_api import ReferenceAPI
    api = ReferenceAPI(); api.login()
    meta = api.doctype_meta('Job Card Creation')
    fields = api.fields('Job Card Creation')
"""
from __future__ import annotations

import http.cookiejar
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request

CACHE_DIR = os.path.join('.audit_cache', 'reference')


def _load_env(path='.env'):
    env = {}
    if not os.path.exists(path):
        return env
    for line in open(path, encoding='utf-8'):
        line = line.strip()
        if line and not line.startswith('#') and '=' in line:
            k, v = line.split('=', 1)
            env[k.strip()] = v.strip()
    return env


class ReferenceAPIError(RuntimeError):
    pass


class ReferenceAPI:
    def __init__(self, base=None, user=None, password=None, timeout=30, cache=True):
        env = _load_env()
        raw = base or env.get('REFERENCE_ERP_URL', '')
        # .env points at the desk URL (/app/ssbikez); we need the site root.
        parts = urllib.parse.urlsplit(raw)
        self.base = f'{parts.scheme}://{parts.netloc}' if parts.netloc else raw.rstrip('/')
        self.user = user or env.get('REFERENCE_ERP_USER', '')
        self._password = password or env.get('REFERENCE_ERP_PASSWORD', '')
        self.timeout = timeout
        self.cache = cache
        self._jar = http.cookiejar.CookieJar()
        self._opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(self._jar))
        self._logged_in = False
        if cache:
            os.makedirs(CACHE_DIR, exist_ok=True)

    # -- auth -------------------------------------------------------------
    def login(self):
        if self._logged_in:
            return True
        if not (self.base and self.user and self._password):
            raise ReferenceAPIError(
                'Missing REFERENCE_ERP_URL / _USER / _PASSWORD in .env')
        data = urllib.parse.urlencode(
            {'usr': self.user, 'pwd': self._password}).encode()
        try:
            resp = self._opener.open(self.base + '/api/method/login', data,
                                     timeout=self.timeout)
        except urllib.error.URLError as exc:
            raise ReferenceAPIError(f'Cannot reach {self.base}: {exc.reason}') from None
        body = json.loads(resp.read())
        if body.get('message') != 'Logged In':
            raise ReferenceAPIError(f'Login rejected: {body.get("message")}')
        self._logged_in = True
        return True

    # -- read -------------------------------------------------------------
    def _get(self, path, params=None, retries=2):
        """The only request method. GET only, by design."""
        if not self._logged_in:
            self.login()
        url = self.base + path
        if params:
            url += '?' + urllib.parse.urlencode(params)
        last = None
        for attempt in range(retries + 1):
            try:
                resp = self._opener.open(url, timeout=self.timeout)
                return json.loads(resp.read())
            except urllib.error.HTTPError as exc:
                if exc.code in (403, 404):          # real answer, not a blip
                    raise ReferenceAPIError(f'HTTP {exc.code} for {path}') from None
                last = exc
            except urllib.error.URLError as exc:
                last = exc
            if attempt < retries:
                time.sleep(1.5 * (attempt + 1))
        raise ReferenceAPIError(f'GET {path} failed after retries: {last}')

    # -- cache ------------------------------------------------------------
    def _cache_path(self, key):
        safe = urllib.parse.quote(key, safe='')
        return os.path.join(CACHE_DIR, f'{safe}.json')

    def _cached(self, key, producer):
        if not self.cache:
            return producer()
        p = self._cache_path(key)
        if os.path.exists(p):
            try:
                return json.load(open(p, encoding='utf-8'))
            except (json.JSONDecodeError, OSError):
                pass                                 # bad cache -> refetch
        val = producer()
        try:
            json.dump(val, open(p, 'w', encoding='utf-8'))
        except OSError:
            pass                                     # cache is best-effort
        return val

    # -- public -----------------------------------------------------------
    def doctype_meta(self, name):
        """Full DocType definition, including its `fields` list."""
        return self._cached(
            f'doctype::{name}',
            lambda: self._get(f'/api/resource/DocType/{urllib.parse.quote(name)}')['data'],
        )

    def fields(self, name):
        """[(fieldname, fieldtype, label, options, reqd)] for a doctype."""
        meta = self.doctype_meta(name)
        return [
            (f.get('fieldname') or '', f.get('fieldtype') or '',
             f.get('label') or '', f.get('options') or '', int(f.get('reqd') or 0))
            for f in meta.get('fields', [])
        ]

    # The reference's own doctypes live in the `Ssbikez` module. They are NOT
    # flagged custom=1 (only 2 doctypes are), so filtering on `custom` returns
    # almost nothing -- filter on module instead. 429 doctypes, which matches
    # the "429 custom doctypes" figure the audit has used throughout.
    MODULE = 'Ssbikez'

    def list_doctypes(self, module=MODULE, limit=3000):
        """Names of the reference's own doctypes (module-scoped)."""
        params = {'limit_page_length': limit, 'fields': json.dumps(['name'])}
        if module:
            params['filters'] = json.dumps([['module', '=', module]])
        return [d['name'] for d in self._cached(
            f'doctypes::module={module}',
            lambda: self._get('/api/resource/DocType', params),
        )['data']]

    def child_parents(self):
        """Map child-table doctype -> [parent doctypes that embed it].

        This is the thing name-matching could never infer: a Table field's
        `options` names the child doctype explicitly, so the live meta tells us
        each child table's real parent(s).
        """
        out = {}
        for parent in self.list_doctypes():
            try:
                for fname, ftype, _lbl, opts, _r in self.fields(parent):
                    if ftype in ('Table', 'Table MultiSelect') and opts:
                        out.setdefault(opts, []).append(parent)
            except ReferenceAPIError:
                continue
        return out


if __name__ == '__main__':
    api = ReferenceAPI()
    api.login()
    print('connected to', api.base)
    print('custom doctypes:', len(api.list_doctypes()))
    print('Job Card Creation fields:', len(api.fields('Job Card Creation')))
