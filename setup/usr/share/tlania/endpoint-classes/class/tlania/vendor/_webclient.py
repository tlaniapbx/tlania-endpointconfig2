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
'''Pequeñas utilidades HTTP de la biblioteca estándar compartidas por las clases de fabricantes.

Esto no es un fabricante: el guion bajo inicial lo mantiene fuera del espacio de nombres de
fabricantes que tlania-endpointconfig importa como tlania.vendor.<NOMBRE>.

El código de los fabricantes se escribió para urllib2, que aceptaba cuerpos de petición str
y devolvía respuestas str. urllib.request necesita cuerpos bytes y
devuelve bytes, y cada petición necesita un tiempo de espera explícito ahora que las
peticiones se ejecutan en hilos de trabajo en lugar de greenthreads de eventlet. Las utilidades
de abajo se encargan de ambas cosas, de modo que cada fabricante conserva su lógica original de peticiones.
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
    '''Convierte el cuerpo de una petición a bytes. Los diccionarios y las listas de pares se codifican como formulario.'''
    if data is None or isinstance(data, bytes):
        return data
    if isinstance(data, (dict, list, tuple)):
        data = urlencode(data)
    return str(data).encode('utf-8')


def to_text(data):
    '''Decodifica el cuerpo de una respuesta. Los bytes no decodificables se reemplazan, nunca es un error fatal.'''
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
    '''Abridor de urllib.request que acepta cuerpos str y aplica un tiempo de espera.'''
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
    '''Abridor con credenciales HTTP Basic (y opcionalmente Digest) para baseurl.'''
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
    '''Valor de un encabezado Authorization para la autenticación HTTP Basic.'''
    token = ('%s:%s' % (username, password)).encode('utf-8')
    return 'Basic ' + base64.b64encode(token).decode('ascii')


def multipart_body(boundary, parts):
    '''Construye un cuerpo multipart/form-data como bytes.

    parts es una lista de (encabezados, contenido) donde encabezados es la lista de líneas de
    encabezado de la parte y contenido es str o bytes. El formato (finales de línea CRLF,
    límite de cierre) es el que el código de los fabricantes construía a mano antes.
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
