# vim: set fileencoding=utf-8 :
# vim: set expandtab tabstop=4 softtabstop=4 shiftwidth=4:
# +----------------------------------------------------------------------+
# | Issabel - endpoint configurator                                      |
# +----------------------------------------------------------------------+
# | The contents of this file are subject to the General Public License  |
# | (GPL) Version 2 (the "License"); you may not use this file except in |
# | compliance with the License. You may obtain a copy of the License at |
# | http://www.opensource.org/licenses/gpl-license.php                   |
# +----------------------------------------------------------------------+
'''Small stdlib HTTP helpers shared by the vendor classes.

This is not a vendor: the leading underscore keeps it out of the manufacturer
namespace that issabel-endpointconfig imports as issabel.vendor.<NAME>.

The vendor code was written against urllib2, which accepted str request
bodies and returned str responses. urllib.request needs bytes bodies and
returns bytes, and every request needs an explicit timeout now that the
requests run in worker threads instead of eventlet greenthreads. The helpers
below take care of both, so each vendor keeps its original request logic.
'''
import base64
import http.cookiejar
import urllib.error
import urllib.parse
import urllib.request

# Segundos de espera para que un teléfono responda a una petición HTTP
DEFAULT_TIMEOUT = 30

HTTPError = urllib.error.HTTPError
URLError = urllib.error.URLError
urlencode = urllib.parse.urlencode
quote_plus = urllib.parse.quote_plus


def to_bytes(data):
    '''Convert a request body to bytes. dicts and lists of pairs are form-encoded.'''
    if data is None or isinstance(data, bytes):
        return data
    if isinstance(data, (dict, list, tuple)):
        data = urlencode(data)
    return str(data).encode('utf-8')


def to_text(data):
    '''Decode a response body. Undecodable bytes are replaced, never fatal.'''
    if isinstance(data, str):
        return data
    return data.decode('utf-8', 'replace')


def read_text(response):
    return to_text(response.read())


def Request(url, data=None, headers=None, method=None):
    return urllib.request.Request(url, to_bytes(data), headers or {}, method=method)


def urlopen(url, data=None, timeout=DEFAULT_TIMEOUT):
    return urllib.request.urlopen(url, to_bytes(data), timeout)


class Opener(object):
    '''urllib.request opener that accepts str bodies and applies a timeout.'''
    def __init__(self, *handlers):
        self._opener = urllib.request.build_opener(*handlers)

    @property
    def addheaders(self):
        return self._opener.addheaders

    @addheaders.setter
    def addheaders(self, headers):
        self._opener.addheaders = list(headers)

    def open(self, url, data=None, timeout=DEFAULT_TIMEOUT):
        if isinstance(url, urllib.request.Request):
            return self._opener.open(url, timeout=timeout)
        return self._opener.open(url, to_bytes(data), timeout)


def build_opener(*handlers):
    return Opener(*handlers)


def auth_opener(baseurl, username, password, digest=False):
    '''Opener with HTTP Basic (and optionally Digest) credentials for baseurl.'''
    password_manager = urllib.request.HTTPPasswordMgrWithDefaultRealm()
    password_manager.add_password(None, baseurl, username, password)
    handlers = [urllib.request.HTTPBasicAuthHandler(password_manager)]
    if digest:
        handlers.append(urllib.request.HTTPDigestAuthHandler(password_manager))
    return Opener(*handlers)


def cookie_opener(cookiejar=None):
    if cookiejar is None:
        cookiejar = http.cookiejar.CookieJar()
    return Opener(urllib.request.HTTPCookieProcessor(cookiejar))


def basic_auth_value(username, password):
    '''Value of an Authorization header for HTTP Basic authentication.'''
    token = ('%s:%s' % (username, password)).encode('utf-8')
    return 'Basic ' + base64.b64encode(token).decode('ascii')


def multipart_body(boundary, parts):
    '''Build a multipart/form-data body as bytes.

    parts is a list of (headers, content) where headers is the list of header
    lines for the part and content is str or bytes. The layout (CRLF line ends,
    closing boundary) is the one the vendor code built by hand before.
    '''
    crlf = b'\r\n'
    marker = b'--' + boundary.encode('ascii')
    body = b''
    for headers, content in parts:
        body += marker + crlf
        for h in headers:
            body += h.encode('utf-8') + crlf
        body += crlf + to_bytes(content) + crlf
    body += marker + b'--' + crlf
    return body
