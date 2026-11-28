# vim: set fileencoding=utf-8 :
# Tlania PBX
# Open Source IP Telephony and Unified Communications
# https://github.com/tlaniapbx
# Based on Issabel 5
#
# Modifications Copyright (C) 2026 Evert Daniel Romero Garrido <tlaniapbx@gmail.com>
# Modified for Tlania: first modification 2026-11-16, last modification 2026-11-21.
#
# SPDX-FileCopyrightText: 2026 Evert Daniel Romero Garrido <tlaniapbx@gmail.com>
# SPDX-License-Identifier: GPL-2.0-only
# vim: set expandtab tabstop=4 softtabstop=4 shiftwidth=4:
# +----------------------------------------------------------------------+
# | The contents of this file are subject to the General Public License  |
# | (GPL) Version 2 (the "License"); you may not use this file except in |
# | compliance with the License. You may obtain a copy of the License at |
# | http://www.opensource.org/licenses/gpl-license.php                   |
# +----------------------------------------------------------------------+
'''
Minimal, thread-safe Asterisk Manager Interface (AMI) client.

Replaces py-Asterisk, which is not packaged for EL10. Only what the endpoint
configurator needs is implemented: Login/Logoff, one action with its
response, actions that answer with an EventList (collected until the
*Complete event), and the Command action in both output forms:

- Asterisk >= 14 (including 22/24): "Response: Success" followed by one
  "Output: <line>" header per output line.
- Legacy: "Response: Follows", raw output lines, then "--END COMMAND--".

Every header name and value sent is checked: CR or LF raises ValueError, so a
value taken from a database or a configuration file cannot inject extra AMI
headers or actions.

The connection is unsubscribed from events (Events: off); unsolicited
messages and messages for other ActionIDs are discarded. One lock serializes
each request/response exchange, so one client can be shared by threads.
'''

import socket
import threading
import itertools
import re

DEFAULT_PORT = 5038
DEFAULT_TIMEOUT = 10

_HEADER_RE = re.compile(r'^([A-Za-z0-9_\-]+):\s?(.*)$')
_END_COMMAND = '--END COMMAND--'


class AMIError(Exception):
    '''Raised on AMI protocol errors, failed login or a closed connection.'''
    pass


class Message(dict):
    '''An AMI message: dict of the first value of every header.

    The full ordered list of (header, value) pairs is kept in `pairs`, so
    repeated headers (Output, Variable) are not lost.
    '''
    def __init__(self, pairs=None):
        dict.__init__(self)
        self.pairs = []
        for k, v in (pairs or []):
            self.add(k, v)

    def add(self, key, value):
        self.pairs.append((key, value))
        if key not in self:
            self[key] = value

    def getall(self, key):
        return [v for k, v in self.pairs if k.lower() == key.lower()]

    def get_ci(self, key, default=None):
        '''Case-insensitive lookup of the first value of a header.'''
        for k, v in self.pairs:
            if k.lower() == key.lower():
                return v
        return default

    def is_success(self):
        return (self.get_ci('Response', '').lower() in ('success', 'follows', 'goodbye'))


def check_header(key, value):
    '''Validate one header. Raise ValueError on CR/LF/NUL (header injection).'''
    key = str(key)
    value = str(value)
    if '\r' in key or '\n' in key or '\0' in key or ':' in key or key.strip() == '':
        raise ValueError('invalid AMI header name: %r' % (key,))
    if '\r' in value or '\n' in value or '\0' in value:
        raise ValueError('CR/LF/NUL not allowed in AMI header %s' % (key,))
    return key, value


def build_action(action, headers=None, variables=None, actionid=None):
    '''Serialize an action to bytes.

    headers: dict or list of (name, value) pairs.
    variables: dict of channel variables, sent as one "Variable: k=v" header
    each (as PJSIPNotify and Originate expect).
    '''
    pairs = [('Action', action)]
    if actionid is not None:
        pairs.append(('ActionID', actionid))
    if headers:
        items = headers.items() if isinstance(headers, dict) else headers
        for k, v in items:
            pairs.append((k, v))
    if variables:
        for k, v in variables.items():
            if '=' in str(k):
                raise ValueError('invalid AMI variable name: %r' % (k,))
            pairs.append(('Variable', '%s=%s' % (k, v)))
    lines = []
    for k, v in pairs:
        k, v = check_header(k, v)
        lines.append('%s: %s\r\n' % (k, v))
    lines.append('\r\n')
    return ''.join(lines).encode('utf-8')


class AMIClient(object):
    def __init__(self, host='127.0.0.1', port=DEFAULT_PORT, timeout=DEFAULT_TIMEOUT):
        self.host = host
        self.port = int(port)
        self.timeout = timeout
        self.banner = None
        self._sock = None
        self._buf = b''
        self._lock = threading.RLock()
        self._ids = itertools.count(1)

    # ---- connection ---------------------------------------------------

    def connect(self):
        with self._lock:
            self._sock = socket.create_connection((self.host, self.port), self.timeout)
            self._sock.settimeout(self.timeout)
            self._buf = b''
            self.banner = self._readline()
            if not self.banner.startswith('Asterisk Call Manager'):
                self.close()
                raise AMIError('unexpected AMI banner: %r' % (self.banner,))
        return self

    def login(self, username, secret):
        r = self.action('Login', [('Username', username), ('Secret', secret),
                                  ('Events', 'off')])
        if r.get_ci('Response', '').lower() != 'success':
            raise AMIError('AMI login failed: %s' % (r.get_ci('Message', ''),))
        return r

    def logoff(self):
        try:
            if self._sock is not None:
                self.action('Logoff')
        except (AMIError, OSError):
            pass
        self.close()

    def close(self):
        with self._lock:
            if self._sock is not None:
                try:
                    self._sock.close()
                except OSError:
                    pass
            self._sock = None
            self._buf = b''

    def is_connected(self):
        return self._sock is not None

    # ---- low level I/O --------------------------------------------------

    def _readline(self):
        while b'\n' not in self._buf:
            chunk = self._sock.recv(4096)
            if not chunk:
                self.close()
                raise AMIError('AMI connection closed by peer')
            self._buf += chunk
        line, self._buf = self._buf.split(b'\n', 1)
        return line.rstrip(b'\r').decode('utf-8', 'replace')

    def _read_message(self):
        '''Read one message (headers until an empty line).'''
        msg = Message()
        while True:
            line = self._readline()
            if line == '':
                if len(msg.pairs) == 0:
                    continue    # tolerar líneas en blanco sueltas entre mensajes
                return msg
            follows = (msg.get_ci('Response', '').lower() == 'follows')
            m = _HEADER_RE.match(line)
            if follows and not (m and m.group(1).lower() in ('privilege', 'actionid')):
                # Salida heredada de Command: líneas en bruto hasta --END COMMAND--. La
                # línea en blanco posterior la omite la siguiente lectura.
                self._read_follows(msg, line)
                return msg
            if m:
                msg.add(m.group(1), m.group(2))
            else:
                msg.add('Output', line)

    def _read_follows(self, msg, line):
        while True:
            if line.endswith(_END_COMMAND):
                rest = line[:-len(_END_COMMAND)]
                if rest.strip() != '':
                    msg.add('Output', rest)
                return
            msg.add('Output', line)
            line = self._readline()

    def _send(self, data):
        if self._sock is None:
            raise AMIError('AMI not connected')
        self._sock.sendall(data)

    def _next_id(self):
        return 'ec-%d' % (next(self._ids),)

    def _read_response(self, actionid):
        while True:
            msg = self._read_message()
            if msg.get_ci('ActionID') != actionid:
                continue    # evento no solicitado o respuesta dirigida a otro
            if msg.get_ci('Response') is not None:
                return msg

    # ---- public API -----------------------------------------------------

    def action(self, action, headers=None, variables=None):
        '''Send an action, return its Response message.'''
        with self._lock:
            actionid = self._next_id()
            data = build_action(action, headers, variables, actionid)
            self._send(data)
            return self._read_response(actionid)

    def action_list(self, action, headers=None):
        '''Send an action that answers with an EventList.

        Return (response, events). events is empty when the response is not
        a success. Collection stops at the event whose name ends in
        "Complete" or carries "EventList: Complete".
        '''
        with self._lock:
            actionid = self._next_id()
            self._send(build_action(action, headers, None, actionid))
            response = self._read_response(actionid)
            events = []
            if not response.is_success():
                return response, events
            if response.get_ci('EventList', '').lower() != 'start':
                return response, events
            while True:
                msg = self._read_message()
                if msg.get_ci('ActionID') != actionid:
                    continue
                name = msg.get_ci('Event', '')
                if name.endswith('Complete') or \
                        msg.get_ci('EventList', '').lower() == 'complete':
                    return response, events
                events.append(msg)

    def command(self, cmd):
        '''Run a CLI command, return the list of output lines.

        Raise AMIError when Asterisk answers with an error.
        '''
        r = self.action('Command', [('Command', cmd)])
        if not r.is_success():
            raise AMIError('AMI command %r failed: %s' % (cmd, r.get_ci('Message', ''),))
        lines = []
        for l in r.getall('Output'):
            lines.extend(l.split('\n'))
        return lines

    # ortografía de py-Asterisk, usada por código de fabricante antiguo
    Command = command


def read_manager_conf(path='/etc/asterisk/manager.conf'):
    '''Parse an Asterisk manager.conf into {section: {key: value}}.

    Tolerates #include/#exec lines, ";" comments, "=>" and template markers
    such as "[admin](+)" that configparser rejects.
    '''
    sections = {}
    current = None
    with open(path, 'r', encoding='utf-8', errors='replace') as f:
        for line in f:
            line = line.split(';', 1)[0].strip()
            if line == '' or line.startswith('#'):
                continue
            m = re.match(r'^\[([^\]]+)\]', line)
            if m:
                current = sections.setdefault(m.group(1).strip(), {})
                continue
            m = re.match(r'^([^=]+?)\s*=>?\s*(.*)$', line)
            if m and current is not None:
                current.setdefault(m.group(1).strip().lower(), m.group(2).strip())
    return sections


def read_tlania_conf_value(key, path='/etc/tlania.conf'):
    try:
        with open(path, 'r', encoding='utf-8', errors='replace') as f:
            for line in f:
                m = re.match(r'^\s*' + re.escape(key) + r'\s*=\s*(.*?)\s*$', line)
                if m:
                    return m.group(1)
    except OSError:
        pass
    return None


def get_admin_credentials(manager_conf='/etc/asterisk/manager.conf',
                          tlania_conf='/etc/tlania.conf'):
    '''Return ((host, port), (user, secret)) for the AMI admin account.

    Same rule as the framework's obtenerClaveAMIAdmin(): the user is always
    "admin". The secret comes from the [admin] section of manager.conf (what
    Asterisk enforces), else amiadminpwd in /etc/tlania.conf, else the
    historical default.
    '''
    port = DEFAULT_PORT
    secret = None
    try:
        conf = read_manager_conf(manager_conf)
    except OSError:
        conf = {}
    general = conf.get('general', {})
    try:
        port = int(general.get('port', DEFAULT_PORT))
    except ValueError:
        port = DEFAULT_PORT
    if 'admin' in conf and conf['admin'].get('secret'):
        secret = conf['admin']['secret']
    if secret is None:
        secret = read_tlania_conf_value('amiadminpwd', tlania_conf)
    if secret is None:
        secret = 'issabel789'
    return ('127.0.0.1', port), ('admin', secret)


_IPV4_RE = re.compile(r'(\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3})')
_UNREACHABLE = ('unavail', 'unavailable', 'removed', 'unreachable')


def _uri_host(uri):
    '''IPv4 host of a SIP URI such as sip:1001@192.168.1.5:5060;ob'''
    m = re.match(r'^sips?:(?:[^@]*@)?\[?([^\]:;>]+)', uri.strip())
    if m and _IPV4_RE.fullmatch(m.group(1)):
        return m.group(1)
    return None


def parse_pjsip_contacts(events):
    '''Turn ContactList events (PJSIPShowContacts) into [(endpoint, ip)].

    The endpoint comes from the Endpoint header, else from the AOR part of
    ObjectName ("1001/sip:1001@1.2.3.4:5060"). The IP is ViaAddr when set,
    else the host of the Uri. Unreachable or removed contacts are skipped.
    '''
    result = []
    for ev in events:
        if ev.get_ci('Status', '').lower() in _UNREACHABLE:
            continue
        objname = ev.get_ci('ObjectName', '')
        endpoint = ev.get_ci('Endpoint') or objname.split('/', 1)[0]
        uri = ev.get_ci('Uri') or ev.get_ci('URI') or \
            (objname.split('/', 1)[1] if '/' in objname else '')
        ip = ev.get_ci('ViaAddr', '').strip()
        if not _IPV4_RE.fullmatch(ip):
            ip = _uri_host(uri)
        if endpoint and ip:
            result.append((endpoint, ip))
    return result


def parse_pjsip_endpoints(events):
    '''Turn EndpointList events (PJSIPShowEndpoints) into [(endpoint, ip)].

    Fallback when PJSIPShowContacts is unavailable: the Contacts header holds
    "aor/uri,aor/uri,". Endpoints whose DeviceState is Unavailable are
    skipped.
    '''
    result = []
    for ev in events:
        if ev.get_ci('DeviceState', '').lower() in _UNREACHABLE:
            continue
        endpoint = ev.get_ci('ObjectName')
        for contact in ev.get_ci('Contacts', '').split(','):
            if '/' not in contact:
                continue
            ip = _uri_host(contact.split('/', 1)[1])
            if endpoint and ip:
                result.append((endpoint, ip))
    return result


def pjsip_registered_contacts(client):
    '''Return [(endpoint, ip)] of reachable PJSIP contacts.

    Uses PJSIPShowContacts, falling back to PJSIPShowEndpoints when the first
    action is refused.
    '''
    r, events = client.action_list('PJSIPShowContacts')
    if r.is_success():
        return parse_pjsip_contacts(events)
    r, events = client.action_list('PJSIPShowEndpoints')
    if r.is_success():
        return parse_pjsip_endpoints(events)
    raise AMIError('PJSIPShowContacts/PJSIPShowEndpoints failed: %s' % (r.get_ci('Message', ''),))


def parse_iax2_peers(lines):
    '''Turn "iax2 show peers" output into [(peer, ip)] of peers with status OK.

    Line format: "2002   127.0.0.1  (D)  255.255.255.255  40001    OK (1 ms)"
    '''
    result = []
    for s in lines:
        j = s.replace('Output: ', '').split()
        if len(j) > 5 and _IPV4_RE.fullmatch(j[1]) and j[5] == 'OK':
            result.append((j[0].split('/', 1)[0], j[1]))
    return result


class AMIPool(object):
    '''Pool facade kept for the BaseEndpoint API (get()/put()).

    All threads share one lazily-connected AMIClient; the client serializes
    exchanges itself. A dead connection is reopened on the next get().
    '''
    def __init__(self, address=None, credentials=None, timeout=DEFAULT_TIMEOUT,
                 client_factory=AMIClient):
        self._address = address
        self._credentials = credentials
        self._timeout = timeout
        self._factory = client_factory
        self._client = None
        self._lock = threading.Lock()

    def get(self):
        with self._lock:
            if self._client is None or not self._client.is_connected():
                if self._address is None or self._credentials is None:
                    self._address, self._credentials = get_admin_credentials()
                c = self._factory(self._address[0], self._address[1], self._timeout)
                c.connect()
                c.login(self._credentials[0], self._credentials[1])
                self._client = c
            return self._client

    def put(self, client):
        pass

    def close(self):
        with self._lock:
            if self._client is not None:
                self._client.logoff()
            self._client = None
