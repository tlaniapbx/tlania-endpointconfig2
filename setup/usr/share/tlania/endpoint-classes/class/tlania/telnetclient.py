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
# | Issabel - endpoint configurator                                      |
# +----------------------------------------------------------------------+
# | The contents of this file are subject to the General Public License  |
# | (GPL) Version 2 (the "License"); you may not use this file except in |
# | compliance with the License. You may obtain a copy of the License at |
# | http://www.opensource.org/licenses/gpl-license.php                   |
# +----------------------------------------------------------------------+
'''Minimal telnet client used by the vendor classes to talk to phones.

telnetlib was removed from the standard library in Python 3.13. The phones
only need a line-oriented session: connect, wait for a prompt, send a command,
wait for the next prompt. This module implements exactly that on top of a
plain socket:

- every option the peer offers or requests is refused (DO -> WONT,
  WILL -> DONT), subnegotiations are discarded, IAC IAC is a literal 0xFF;
- received data is decoded as latin-1 (lossless), so callers work with str
  and str regular expressions;
- write() accepts str (encoded as latin-1, the phones are ASCII-only) or bytes;
- expect() and read_until() return what was read so far when the timeout
  expires, like telnetlib did. A connection closed by the peer before any
  data arrives raises ConnectionError (an OSError, so the existing
  "except socket.error" handlers of the vendor classes catch it), where
  telnetlib raised EOFError.
'''
import re
import socket
import time

DEFAULT_PORT = 23
DEFAULT_TIMEOUT = 10

IAC = 255
DONT = 254
DO = 253
WONT = 252
WILL = 251
SB = 250
SE = 240

_ENCODING = 'latin-1'


class TelnetClient(object):
    def __init__(self, host=None, port=DEFAULT_PORT, timeout=DEFAULT_TIMEOUT):
        self.sock = None
        self.timeout = timeout
        self._buffer = ''       # datos decodificados que el llamador aún no ha consumido
        self._pending = b''     # bytes en bruto que contienen una secuencia IAC incompleta
        self._insb = False      # inside a subnegotiation (IAC SB ... IAC SE)
        self.eof = False
        if host is not None:
            self.open(host, port, timeout)

    def open(self, host, port=DEFAULT_PORT, timeout=DEFAULT_TIMEOUT):
        '''Connect to host:port. Raises socket.timeout / OSError on failure.'''
        self.timeout = timeout
        self.eof = False
        self._buffer = ''
        self._pending = b''
        self._insb = False
        self.sock = socket.create_connection((host, port), timeout)

    def get_socket(self):
        return self.sock

    def settimeout(self, timeout):
        self.timeout = timeout
        if self.sock is not None:
            self.sock.settimeout(timeout)

    def close(self):
        if self.sock is not None:
            try:
                self.sock.close()
            finally:
                self.sock = None
        self.eof = True

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()

    def write(self, data):
        '''Send data to the peer. A literal 0xFF byte is escaped as IAC IAC.'''
        if isinstance(data, str):
            data = data.encode(_ENCODING)
        if self.sock is None:
            raise ConnectionError('telnet connection is closed')
        self.sock.sendall(data.replace(bytes((IAC,)), bytes((IAC, IAC))))

    def _negotiate(self, command, option):
        if command == DO:
            self.sock.sendall(bytes((IAC, WONT, option)))
        elif command == WILL:
            self.sock.sendall(bytes((IAC, DONT, option)))
        # DONT/WONT no necesitan respuesta: la opción ya está desactivada de nuestro lado

    def _process(self, raw):
        '''Strip telnet commands from raw, answer negotiations, return text.'''
        data = self._pending + raw
        self._pending = b''
        out = bytearray()
        i = 0
        n = len(data)
        while i < n:
            c = data[i]
            if c != IAC:
                if not self._insb:
                    out.append(c)
                i += 1
                continue
            if i + 1 >= n:
                self._pending = data[i:]
                break
            cmd = data[i + 1]
            if cmd == IAC:
                if not self._insb:
                    out.append(IAC)
                i += 2
            elif cmd in (DO, DONT, WILL, WONT):
                if i + 2 >= n:
                    self._pending = data[i:]
                    break
                self._negotiate(cmd, data[i + 2])
                i += 3
            elif cmd == SB:
                self._insb = True
                i += 2
            elif cmd == SE:
                self._insb = False
                i += 2
            else:
                # NOP, GA, AYT y similares no llevan datos
                i += 2
        return bytes(out).decode(_ENCODING)

    def _fill(self, deadline):
        '''Read more data into the buffer. Returns False on timeout or EOF.'''
        if self.eof or self.sock is None:
            return False
        if deadline is None:
            remaining = None
        else:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return False
        self.sock.settimeout(remaining)
        try:
            raw = self.sock.recv(4096)
        except socket.timeout:
            return False
        finally:
            if self.sock is not None:
                self.sock.settimeout(self.timeout)
        if not raw:
            self.eof = True
            return False
        self._buffer += self._process(raw)
        return True

    def _deadline(self, timeout):
        if timeout is None:
            timeout = self.timeout
        if timeout is None:
            return None
        return time.monotonic() + timeout

    def _take(self, end):
        text = self._buffer[:end]
        self._buffer = self._buffer[end:]
        return text

    def _eof_check(self):
        if self.eof and not self._buffer:
            raise ConnectionError('telnet connection closed by peer')

    def read_until(self, match, timeout=None):
        '''Read until the string match is seen or timeout expires.

        Returns everything read up to and including match; on timeout or EOF
        returns whatever was read (possibly an empty string).
        '''
        if isinstance(match, bytes):
            match = match.decode(_ENCODING)
        deadline = self._deadline(timeout)
        while True:
            pos = self._buffer.find(match)
            if pos >= 0:
                return self._take(pos + len(match))
            if not self._fill(deadline):
                self._eof_check()
                return self._take(len(self._buffer))

    def expect(self, patterns, timeout=None):
        '''Wait until one of the regular expressions in patterns matches.

        Returns (index, match, text) like telnetlib: index is the position of
        the first pattern that matched, text is everything read up to the end
        of the match. On timeout or EOF returns (-1, None, text_read_so_far).
        '''
        compiled = []
        for p in patterns:
            if isinstance(p, bytes):
                p = p.decode(_ENCODING)
            if isinstance(p, str):
                p = re.compile(p)
            compiled.append(p)
        deadline = self._deadline(timeout)
        while True:
            for idx, regex in enumerate(compiled):
                m = regex.search(self._buffer)
                if m is not None:
                    return (idx, m, self._take(m.end()))
            if not self._fill(deadline):
                self._eof_check()
                return (-1, None, self._take(len(self._buffer)))

    def read_all(self):
        '''Read until the peer closes the connection.

        Raises socket.timeout if the socket timeout expires first, as
        telnetlib did when its socket had a timeout set.
        '''
        while not self.eof and self.sock is not None:
            raw = self.sock.recv(4096)
            if not raw:
                self.eof = True
                break
            self._buffer += self._process(raw)
        return self._take(len(self._buffer))
