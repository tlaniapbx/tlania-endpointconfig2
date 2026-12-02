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
'''Cliente telnet mínimo que usan las clases de fabricantes para comunicarse con los teléfonos.

telnetlib se eliminó de la biblioteca estándar en Python 3.13. Los teléfonos
solo necesitan una sesión orientada a líneas: conectar, esperar un indicador, enviar un comando
y esperar el siguiente indicador. Este módulo implementa exactamente eso sobre un
socket simple:

- se rechaza toda opción que el otro extremo ofrece o solicita (DO -> WONT,
  WILL -> DONT), las subnegociaciones se descartan y IAC IAC es un 0xFF literal;
- los datos recibidos se decodifican como latin-1 (sin pérdida), de modo que los llamadores trabajan con str
  y con expresiones regulares de str;
- write() acepta str (codificado como latin-1, los teléfonos solo usan ASCII) o bytes;
- expect() y read_until() devuelven lo leído hasta el momento cuando se agota el tiempo de espera,
  como hacía telnetlib. Una conexión cerrada por el otro extremo antes de que llegue algún
  dato lanza ConnectionError (un OSError, de modo que los manejadores existentes de
  "except socket.error" de las clases de fabricantes la capturan), donde
  telnetlib lanzaba EOFError.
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
        self._insb = False      # dentro de una subnegociación (IAC SB ... IAC SE)
        self.eof = False
        if host is not None:
            self.open(host, port, timeout)

    def open(self, host, port=DEFAULT_PORT, timeout=DEFAULT_TIMEOUT):
        '''Se conecta a host:puerto. Lanza socket.timeout / OSError si falla.'''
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
        '''Envía datos al otro extremo. Un byte 0xFF literal se escapa como IAC IAC.'''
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
        '''Elimina los comandos telnet de raw, responde las negociaciones y devuelve el texto.'''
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
        '''Lee más datos hacia el búfer. Devuelve False ante un tiempo de espera agotado o EOF.'''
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
        '''Lee hasta ver la cadena match o hasta que expire el tiempo de espera.

        Devuelve todo lo leído hasta incluir match; ante un tiempo de espera agotado o EOF
        devuelve lo que se haya leído (posiblemente una cadena vacía).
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
        '''Espera hasta que coincida una de las expresiones regulares de patterns.

        Devuelve (índice, coincidencia, texto) como telnetlib: el índice es la posición del
        primer patrón que coincidió y el texto es todo lo leído hasta el final
        de la coincidencia. Ante un tiempo de espera agotado o EOF devuelve (-1, None, texto_leído_hasta_ahora).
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
        '''Lee hasta que el otro extremo cierre la conexión.

        Lanza socket.timeout si el tiempo de espera del socket expira primero, como
        hacía telnetlib cuando su socket tenía un tiempo de espera definido.
        '''
        while not self.eof and self.sock is not None:
            raw = self.sock.recv(4096)
            if not raw:
                self.eof = True
                break
            self._buffer += self._process(raw)
        return self._take(len(self._buffer))
