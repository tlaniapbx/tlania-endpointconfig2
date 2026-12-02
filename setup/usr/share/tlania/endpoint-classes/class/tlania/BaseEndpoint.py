# vim: set fileencoding=utf-8 :
# Tlania PBX
# Open Source IP Telephony and Unified Communications
# https://github.com/tlaniapbx
# Based on Issabel 5
#
# Modifications Copyright (C) 2026 Evert Daniel Romero Garrido <tlaniapbx@gmail.com>
# Modified for Tlania: first modification 2026-11-16, last modification 2026-11-22.
#
# SPDX-FileCopyrightText: Copyright (c) 2006 Palosanto Solutions S. A.
# SPDX-FileCopyrightText: The Initial Developer of the Original Code is PaloSanto Solutions
# SPDX-FileCopyrightText: 2026 Evert Daniel Romero Garrido <tlaniapbx@gmail.com>
# SPDX-License-Identifier: GPL-2.0-only
# vim: set expandtab tabstop=4 softtabstop=4 shiftwidth=4:
# Codificación: UTF-8
# +----------------------------------------------------------------------+
# | Issabel version 4.0.4                                                |
# | http://www.issabel.org                                               |
# +----------------------------------------------------------------------+
# | Copyright (c) 2006 Palosanto Solutions S. A.                         |
# +----------------------------------------------------------------------+
# | Cdla. Nueva Kennedy Calle E 222 y 9na. Este                          |
# | Telfs. 2283-268, 2294-440, 2284-356                                  |
# | Guayaquil - Ecuador                                                  |
# | http://www.palosanto.com                                             |
# +----------------------------------------------------------------------+
# | The contents of this file are subject to the General Public License  |
# | (GPL) Version 2 (the "License"); you may not use this file except in |
# | compliance with the License. You may obtain a copy of the License at |
# | http://www.opensource.org/licenses/gpl-license.php                   |
# |                                                                      |
# | Software distributed under the License is distributed on an "AS IS"  |
# | basis, WITHOUT WARRANTY OF ANY KIND, either express or implied. See  |
# | the License for the specific language governing rights and           |
# | limitations under the License.                                       |
# +----------------------------------------------------------------------+
# | The Initial Developer of the Original Code is PaloSanto Solutions    |
# +----------------------------------------------------------------------+
# $Id: dialerd,v 1.2 2008/09/08 18:29:36 alex Exp $
import logging
import tempita
import re
import os
import socket
import time
import urllib.request
import urllib.error
from urllib.parse import urlencode
import errno
import secrets
import stat
from os.path import isfile
import MySQLdb

from tlania.ami import AMIError

# Capa de plataforma de Tlania (tlania-config_helpers): el archivo de datos es la plataforma, no hay
# detección del sistema operativo. Las mismas reglas que /usr/share/tlania/platform.sh, que este lector mínimo replica
# (Python no tiene un equivalente distribuido): líneas "clave=valor", líneas de comentario "#", líneas en blanco; un CR justo
# antes del salto de línea es el fin de línea (CRLF), cualquier otro CR es dato; la clave y el valor se recortan de
# espacios y tabuladores; un valor puede contener "="; sin comillas ni expansión; el archivo
# se analiza como texto, nunca se ejecuta. Errores: una línea sin "=", una clave no válida o duplicada,
# una clave desconocida o vacía. TLANIA_PLATFORM_FILE selecciona otro archivo de datos solo cuando no se
# ejecuta como root; como root el archivo debe pertenecer a root y no ser escribible por grupo ni por otros.
PLATFORM_FILE = '/usr/share/tlania/platform.d/debian13.conf'
_PLATFORM_KEY_RE = re.compile(r'\A[A-Za-z0-9_.-]+\Z')


def _platform_parse(path, euid):
    if not os.path.isfile(path) or not os.access(path, os.R_OK):
        raise RuntimeError('cannot read data file %s' % path)
    with open(path, 'rb') as f:
        st = os.fstat(f.fileno())
        if not stat.S_ISREG(st.st_mode):
            raise RuntimeError('data file %s is not a regular file' % path)
        if euid == 0:
            if st.st_mode & 0o022:
                raise RuntimeError('data file %s is group- or world-writable' % path)
            if st.st_uid != 0:
                raise RuntimeError('data file %s is not owned by root' % path)
        data = f.read()
    values = {}
    for n, raw in enumerate(data.split(b'\n'), 1):
        line = raw.decode('utf-8', 'surrogateescape')
        if line.endswith('\r'):
            line = line[:-1]
        t = line.strip(' \t')
        if t == '' or t.startswith('#'):
            continue
        if '=' not in line:
            raise RuntimeError("%s:%d: malformed line (no '=')" % (path, n))
        k, v = line.split('=', 1)
        k = k.strip(' \t')
        if not _PLATFORM_KEY_RE.match(k):
            raise RuntimeError("%s:%d: invalid key '%s'" % (path, n, k))
        if k in values:
            raise RuntimeError("%s:%d: duplicate key '%s'" % (path, n, k))
        values[k] = v.strip(' \t')
    return values


def platform_get(key, path=None, euid=None):
    '''Valor de una clave de plataforma; RuntimeError que nombra la clave cuando no se puede leer.'''
    if euid is None:
        euid = os.geteuid()
    if path is None:
        path = PLATFORM_FILE
        if euid != 0 and os.environ.get('TLANIA_PLATFORM_FILE'):
            path = os.environ['TLANIA_PLATFORM_FILE']
    try:
        values = _platform_parse(path, euid)
    except (OSError, RuntimeError) as e:
        raise RuntimeError("platform: key '%s' cannot be read: %s" % (key, e))
    if key not in values:
        raise RuntimeError("platform: key '%s' is unknown (%s)" % (key, path))
    if values[key] == '':
        raise RuntimeError("platform: key '%s' is empty (%s)" % (key, path))
    return values[key]


ENDPOINT_DIR = '/usr/share/tlania/endpoint-classes'
ENDPOINT_CUSTOM_DIR = '/etc/tlania/endpoint-classes'
TFTP_DIR = platform_get('dir.tftp_root')

# nombres de evento de sip_notify.conf de chan_sip usados por las clases de fabricante, asignados a
# la cabecera Event enviada mediante AMI PJSIPNotify. El mismo mapa que tlaniaPBX
# (restart/functions.inc.php sip_notify()).
PJSIP_NOTIFY_EVENTS = {
    'aastra-check-cfg'      : 'check-sync',
    'grandstream-check-cfg' : 'check-sync',
    'reboot-snom'           : 'reboot',
    'cisco-check-cfg'       : 'check-sync',
    'polycom-check-cfg'     : 'check-sync',
    'reboot-yealink'        : 'check-sync;reboot=true',
}

# Tecnologías de cuenta alcanzadas mediante PJSIP. Asterisk 22/24 no tiene chan_sip, por lo que
# las filas 'sip' heredadas se manejan como endpoints PJSIP del mismo nombre.
SIP_TECHS = ('sip', 'pjsip')

def generateAuthToken():
    '''Token de phonesrv por endpoint: 40 caracteres hexadecimales del CSPRNG del sistema operativo.

    La misma longitud que el resumen hexadecimal SHA1 anterior almacenado en
    endpoint.authtoken_sha1.
    '''
    return secrets.token_hex(20)

class BaseEndpoint(object):
    
    @staticmethod
    def updateGlobalConfig(serveriplist, amipool, endpoints):
        '''Prepara el entorno global de este fabricante

        Normalmente esto implica crear una estructura de directorios bajo TFTP_DIR
        y/o crear archivos de configuración globales bajo el mismo directorio.
        '''
        return True

    @staticmethod
    def chooseServerIP(iplist, endpointIp):
        '''Elige una IP del servidor cuya red coincide con la del endpoint'''
        defaultip = None
        ip = endpointIp.split('.')
        ipval = (int(ip[0]) << 24) | (int(ip[1]) << 16) | (int(ip[2]) << 8) | int(ip[3])
        for serverip in iplist:
            netinfo = iplist[serverip]
            if defaultip == None: defaultip = serverip
            if (ipval & netinfo['netmask']) == netinfo['network']:
                return serverip
        return defaultip
    
    def __init__(self, sVendorName, amipool, dbpool, sServerIP, sIP, mac):
        '''Constructor de la clase base de un endpoint. '''
        self._vendorname = str(sVendorName)
        self._amipool = amipool
        self._dbpool = dbpool
        self._serverip = str(sServerIP)
        self._ip = str(sIP)
        self._mac = mac
        self.max_accounts = 1
        self.static_ip_supported = False
        self.dynamic_ip_supported = True
        self._model = None
        self._max_sip_accounts = 1
        self._max_iax2_accounts = 0
        self._http_username = None
        self._http_password = None
        self._telnet_username = None
        self._telnet_password = None
        self._ssh_username = None
        self._ssh_password = None
        self._dhcp = True
        self._static_ip = None
        self._static_mask = None
        self._static_gw = None
        self._static_dns1 = None
        self._static_dns2 = None
        self._accounts = []
        self._endpointdir = ENDPOINT_DIR
        self._tftpdir = TFTP_DIR
        self._authtoken_sha1 = None
    
    def getIP(self):
        return self._ip
    
    def setModel(self, sModel):
        '''Asigna un modelo a un fabricante de endpoints

        Debe sobrescribirse: la implementación predeterminada asigna cualquier modelo sin ninguna verificación.
        '''
        self._model = str(sModel)
        return True
    
    def probeModel(self):
        '''Intenta sondear el modelo del teléfono

        Debe sobrescribirse: la implementación predeterminada no sondea nada.
        '''
        pass
    
    def setExtraParameters(self, param):
        '''Asigna parámetros adicionales para el endpoint 
        
        La implementación predeterminada reconoce las siguientes palabras clave:
        max_sip_accounts
        max_iax2_accounts
        http_username
        http_password
        telnet_username
        telnet_password
        ssh_username
        ssh_password
        dhcp
        static_ip
        statig_gw
        static_mask
        static_dns1
        static_dns2
        
        Este método debe extenderse para almacenar parámetros adicionales más allá de estos 
        '''
        baseparam = ('max_sip_accounts', 'max_iax2_accounts', 'http_username',
            'http_password', 'telnet_username', 'telnet_password', 'dhcp',
            'static_ip', 'static_gw', 'static_mask', 'static_dns1', 'static_dns2',
            'ssh_username', 'ssh_password')
        for k in param:
            if k in baseparam: setattr(self, '_' + k, param[k])
        self._max_sip_accounts = int(self._max_sip_accounts)
        self._max_iax2_accounts = int(self._max_iax2_accounts)
        self._dhcp = bool(int(self._dhcp))
        
        if (not self.dynamic_ip_supported) and self._dhcp:
            logging.error('Endpoint %s@%s does not support dynamic IP configuration' % (self._vendorname, self._ip))
            return False
        if (not self.static_ip_supported) and (not self._dhcp):
            logging.error('Endpoint %s@%s does not support static IP configuration' % (self._vendorname, self._ip))
            return False
        
        if self._dhcp:
            self._static_ip = None
            self._static_mask = None
            self._static_gw = None
            self._static_dns1 = None
            self._static_dns2 = None
        else:
            if self._static_ip == None or self._static_mask == None:
                logging.error('Endpoint %s@%s requires static_ip and static_mask' %
                    (self._vendorname, self._ip))
                return False
            for k in ('_static_ip', '_static_mask', '_static_gw', '_static_dns1', '_static_dns2'):
                v = getattr(self, k)
                if v != None:
                    if v == '0.0.0.0' or not re.search(r'^\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}$', v):
                        logging.error('Endpoint %s@%s found invalid IP address: %s' %
                            (self._vendorname, self._ip, v))
                        return False
        return True
    
    def setAccountList(self, accountlist):
        '''Asigna la lista de cuentas por configurar en este endpoint

        Esta implementación advierte si la lista contiene más cuentas de las
        que admite el modelo en particular
        '''
        totaltech = {'sip' : 0, 'iax2': 0}
        total= 0
        for account in accountlist:
            techi = account.tech
            if techi == 'pjsip':
                techi = 'sip'
            totaltech[techi] += 1
            total += 1
            max_tech_accounts = getattr(self, '_max_' + techi + '_accounts', 0)
            if total <= self.max_accounts and totaltech[techi] <= max_tech_accounts:
                self._accounts.append(account)
        for tech in totaltech:
            max_tech_accounts = getattr(self, '_max_' + tech + '_accounts', 0)
            if totaltech[tech] > max_tech_accounts:
                if max_tech_accounts > 0:
                    logging.warning(
                        'Endpoint %s@%s only supports %d %s accounts, got %d - only %d accounts will be configured' %
                        (self._vendorname, self._ip, max_tech_accounts, tech, totaltech[tech], max_tech_accounts))
                else:
                    logging.warning(
                        'Endpoint %s@%s does not support %s accounts' %
                        (self._vendorname, self._ip, tech))
    
    def updateLocalConfig(self):
        logging.error('Endpoint %s@%s unimplemented updateLocalConfig' % (self._vendorname, self._ip))
        return False
    
    def _amireboot(self, sNotify):
        '''Envía un SIP NOTIFY mediante AMI PJSIPNotify para reiniciar o resincronizar un teléfono

        sNotify es el nombre histórico de sip_notify.conf de chan_sip (por ejemplo
        'reboot-yealink'); se traduce con PJSIP_NOTIFY_EVENTS, por lo que no se necesita
        ninguna entrada de pjsip_notify.conf. El NOTIFY va a la primera
        cuenta SIP/PJSIP registrada del teléfono (por nombre de endpoint) o, si no,
        directamente a la IP del teléfono (URI: sip:<ip>). Los nombres desconocidos se registran
        y se ignoran. Devuelve True cuando Asterisk aceptó el NOTIFY.
        '''
        event = PJSIP_NOTIFY_EVENTS.get(sNotify)
        if event is None:
            logging.warning('Endpoint %s@%s: no PJSIP NOTIFY event for "%s", reboot skipped' %
                (self._vendorname, self._ip, sNotify))
            return False
        headers = [('URI', 'sip:' + self._ip)]
        for account in self._accounts:
            if account.tech in SIP_TECHS and account.registered:
                headers = [('Endpoint', account.account)]
                break
        try:
            ami = self._amipool.get()
            r = ami.action('PJSIPNotify', headers, {'Event': event})
            self._amipool.put(ami)
        except (AMIError, OSError, ValueError) as e:
            logging.error('Endpoint %s@%s failed to send PJSIPNotify - %s' %
                (self._vendorname, self._ip, str(e)))
            return False
        if not r.is_success():
            logging.warning('Endpoint %s@%s PJSIPNotify %s refused - %s' %
                (self._vendorname, self._ip, event, r.get_ci('Message', '')))
            return False
        return True

    def _hasRegisteredExtension(self):
        '''Devuelve True si al menos una cuenta SIP/PJSIP configurada está registrada'''
        for endpoint in self._accounts:
            if endpoint.tech in SIP_TECHS and endpoint.registered:
                return True
        return False

    def _unregister(self):
        '''Fuerza la baja del registro

        Método para forzar la baja del registro del endpoint registrado como paso
        final al reiniciar el teléfono.

        PJSIP no tiene ninguna acción de AMI/CLI que elimine un registro
        entrante (PJSIPUnregister solo afecta los registros salientes de troncales), por lo que
        las cuentas SIP/PJSIP se dejan intactas: el teléfono reiniciado reemplaza su
        contacto cuando se registra de nuevo. Los peers IAX2 conservan "iax2 unregister".
        '''
        ami = None
        for account in self._accounts:
            if not account.registered:
                continue
            if account.tech in SIP_TECHS:
                logging.debug('Endpoint %s@%s: PJSIP account %s left registered (no inbound unregister in PJSIP)' %
                    (self._vendorname, self._ip, account.account))
                continue
            if account.tech == 'iax2':
                try:
                    if ami is None:
                        ami = self._amipool.get()
                    ami.command('iax2 unregister ' + account.account)
                except (AMIError, OSError, ValueError) as e:
                    logging.warning('Endpoint %s@%s failed to unregister IAX2/%s - %s' %
                        (self._vendorname, self._ip, account.account, str(e)))
        if ami is not None:
            self._amipool.put(ami)
    
    def _saveVendor(self, sVendor):
        '''Fuerza un fabricante distinto del predeterminado de la clase.

        Esto debe hacerse solo durante el sondeo del modelo. De lo contrario el comportamiento no está definido.
        '''
        if self._vendorname == sVendor: return
        
        dbconn = None
        try:
            dbconn = self._dbpool.get()
            sth = dbconn.cursor()
    
            # Consultar el ID de modelo del modelo identificado
            sth.execute('SELECT id FROM manufacturer WHERE name = %s', (sVendor,))
            row = sth.fetchone()
            if row != None:
                sth.execute('UPDATE endpoint SET id_manufacturer = %s, id_model = NULL WHERE last_known_ipv4 = %s',
                            (row[0], self._ip))
                dbconn.commit()
                self._vendorname = sVendor
            else:
                logging.warning('Endpoint %s@%s failed to save unknown vendor "%s"' %
                        (self._vendorname, self._ip, sVendor))
            self._dbpool.put(dbconn)
        except MySQLdb.Error as e:
            logging.error('Endpoint %s@%s failed to query database - %s' %
                (self._vendorname, self._ip, str(e)))
            if dbconn != None: self._dbpool.put(dbconn)
    
    def _saveModel(self, sModel):
        '''Guarda en la base de datos la identificación de un modelo sondeado '''
        dbconn = None
        try:
            dbconn = self._dbpool.get()
            sth = dbconn.cursor()
    
            # Consultar el ID de modelo del modelo identificado
            sth.execute(
                'SELECT model.id FROM model, manufacturer '\
                'WHERE model.id_manufacturer = manufacturer.id '\
                    'AND manufacturer.name = %s AND model.name = %s',
                (self._vendorname, sModel))
            row = sth.fetchone()
            if row != None:
                sth.execute('UPDATE endpoint SET id_model = %s WHERE last_known_ipv4 = %s',
                            (row[0], self._ip))
                dbconn.commit()
            else:
                logging.warning('Endpoint %s@%s failed to save unknown model "%s"' %
                        (self._vendorname, self._ip, sModel))
            self._dbpool.put(dbconn)
        except MySQLdb.Error as e:
            logging.error('Endpoint %s@%s failed to query database - %s' %
                (self._vendorname, self._ip, str(e)))
            if dbconn != None:
                dbconn.rollback()
                self._dbpool.put(dbconn)
    
    def _setConfigured(self):
        dbconn = None
        try:
            dbconn = self._dbpool.get()
            sth = dbconn.cursor()
            sth.execute('SELECT id FROM endpoint WHERE last_known_ipv4 = %s', (self._ip,));
            row = sth.fetchone()
            if row != None:
                id = row[0]
            
                sth.execute(\
                    'UPDATE endpoint SET last_configured = NOW(), selected = 0, authtoken_sha1 = %s WHERE id = %s',\
                    (self._authtoken_sha1, id,))
                if not self._dhcp and self._static_ip != None and self._static_ip != self._ip:
                    sth.execute('UPDATE endpoint SET last_known_ipv4 = %s WHERE id = %s', (self._static_ip, id,))
                    self._ip = self._static_ip
            sth.close()
            dbconn.commit()
            self._dbpool.put(dbconn)
        except MySQLdb.Error as e:
            logging.error('Endpoint %s@%s failed to save configured status - %s' %
                (self._vendorname, self._ip, str(e)))
            if dbconn != None:
                dbconn.rollback()
                self._dbpool.put(dbconn)
    
    def _prepareVarList(self):
        '''Prepara la lista de variables comunes que se sustituyen en la plantilla '''
        self._authtoken_sha1 = generateAuthToken()
        
        vars = {
            'server_ip'         :   self._serverip,
            'static_ip'         :   self._static_ip,
            'static_mask'       :   self._static_mask,
            'static_gateway'    :   self._static_gw,
            'static_dns1'       :   self._static_dns1,
            'static_dns2'       :   self._static_dns2,
            'sip'               :   [],
            'max_sip_accounts'  :   self._max_sip_accounts,
            'enable_dhcp'       :   int(self._dhcp),
            'phonesrv'          :   self._buildPhoneProv(self._serverip, self._vendorname, self._authtoken_sha1),
        }
        for account in self._accounts:
            if account.tech == 'sip' or account.tech == 'pjsip':
                vars['sip'].append(account)
        
        # Guardar el hash de autenticación AHORA para tenerlo disponible en las peticiones HTTP
        dbconn = None
        try:
            dbconn = self._dbpool.get()
            sth = dbconn.cursor()
            sth.execute('SELECT id FROM endpoint WHERE last_known_ipv4 = %s', (self._ip,));
            row = sth.fetchone()
            if row != None:
                id = row[0]
            
                sth.execute(\
                    'UPDATE endpoint SET authtoken_sha1 = %s WHERE id = %s',\
                    (self._authtoken_sha1, id,))
            sth.close()
            dbconn.commit()
            self._dbpool.put(dbconn)
        except MySQLdb.Error as e:
            logging.error('Endpoint %s@%s failed to save authtoken - %s' %
                (self._vendorname, self._ip, str(e)))
            if dbconn != None:
                dbconn.rollback()
                self._dbpool.put(dbconn)
        
        return vars
    
    def _doAuthGet(self, urlpath):
        '''Realiza un HTTP GET sobre una URL en particular usando las credenciales HTTP

        Implementado con _doAuthPost
        '''
        return self._doAuthPost(urlpath, None)
    
    def _doAuthPost(self, urlpath, postvars):
        '''Realiza un HTTP POST sobre una URL en particular usando las credenciales HTTP

        Este método se usa con frecuencia para hacer que el teléfono use el servidor Elastix
        como fuente TFTP para el autoaprovisionamiento.
        ''' 
        password_manager = urllib.request.HTTPPasswordMgrWithDefaultRealm()
        password_manager.add_password(None, 'http://' + self._ip + '/',
            self._http_username, self._http_password)
        basic_auth_handler = urllib.request.HTTPBasicAuthHandler(password_manager)
        digest_auth_handler = urllib.request.HTTPDigestAuthHandler(password_manager)
        opener = urllib.request.build_opener(basic_auth_handler, digest_auth_handler)
        if postvars != None:
            opener.addheaders = [('Content-Type', 'application/x-www-form-urlencoded')]
            if not isinstance(postvars, (str, bytes)):
                postvars = urlencode(postvars)
            if isinstance(postvars, str):
                postvars = postvars.encode('utf-8')
        try:
            opener.open('http://' + self._ip + urlpath, postvars).close()
        except urllib.error.HTTPError as e:
            logging.error('Endpoint %s@%s failed to authenticate - %s' %
                (self._vendorname, self._ip, str(e)))
            return False
        except urllib.error.URLError as e:
            logging.error('Endpoint %s@%s failed to authenticate - %s' %
                (self._vendorname, self._ip, str(e)))
            return False
        except OSError as e:
            logging.error('Endpoint %s@%s failed to connect - %s' %
                (self._vendorname, self._ip, str(e)))
            return False
        return True

    @staticmethod
    def _buildPhoneProv(serverip, vendor, authtoken):
        return 'http://' + serverip + '/modules/endpoint_configurator/phonesrv/phonesrv.php/' + vendor + '/' + authtoken
    
    @staticmethod
    def _fetchTemplate(sTemplate, vars):
        tmpl = tempita.Template.from_filename(ENDPOINT_DIR + '/tpl/' + sTemplate, encoding='utf-8')
        # Verificar si hay un directorio DIR personalizado
        if isfile (ENDPOINT_CUSTOM_DIR + '/tpl/' + sTemplate):
            tmpl = tempita.Template.from_filename(ENDPOINT_CUSTOM_DIR + '/tpl/' + sTemplate, encoding='utf-8')
        return tmpl.substitute(vars)
    
    @staticmethod
    def _writeTemplate(sTemplate, vars, sOutput):
        BaseEndpoint._writeContent(sOutput, BaseEndpoint._fetchTemplate(sTemplate, vars))

    @staticmethod
    def _writeContent(filepath, content):
        '''Escribe el contenido (str, codificado como UTF-8, o bytes) en filepath'''
        if isinstance(content, str):
            content = content.encode('utf-8')
        # Eliminar antes de sobrescribir para manejar la restauración de Backup/Restore como root
        try:
            os.unlink(filepath)
        except OSError as e:
            # ignorar "no such file", volver a lanzar cualquier otro error
            if e.errno != errno.ENOENT: raise e
        with open(filepath, 'wb') as f:
            f.write(content)

    @staticmethod
    def deleteGlobalContent(serveriplist, amipool, endpoints):
        # La implementación por defecto no hace nada
        return True

    def deleteContent(self):
        # La implementación por defecto elimina todos los archivos del directorio TFTP
        # con un nombre que contenga una dirección MAC en minúsculas o mayúsculas que 
        # coincida con la asignada al endpoint
        if self._mac is None:
            self._unregister()
            return
        lcasemac = self._mac.replace(':', '').lower()
        ucasemac = self._mac.replace(':', '').upper()
        for filename in os.listdir(TFTP_DIR):
            if (lcasemac in filename) or (ucasemac in filename):
                os.unlink(TFTP_DIR + '/' + filename)
        
        # Anular el registro de las cuentas
        self._unregister()
 
    @staticmethod
    def getTimezoneOffset():
        return -1 * time.timezone
