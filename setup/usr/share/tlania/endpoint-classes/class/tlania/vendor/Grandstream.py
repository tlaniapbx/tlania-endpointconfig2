# vim: set fileencoding=utf-8 :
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
import os
import re
import socket
import struct
import json
import time
import http.client
import http.cookiejar
import paramiko
from tlania.BaseEndpoint import BaseEndpoint
from tlania.telnetclient import TelnetClient
from tlania.vendor import _webclient
from tlania.vendor._webclient import urlencode

class Endpoint(BaseEndpoint):
    def __init__(self, amipool, dbpool, sServerIP, sIP, mac):
        BaseEndpoint.__init__(self, 'Grandstream', amipool, dbpool, sServerIP, sIP, mac)

        # Calcular la zona horaria, 'auto' o desfase GMT en minutos +720
        #self._timeZone = BaseEndpoint.getTimezoneOffset() / 60 + 720
        self._timeZone = 'auto'
        self._language = 'es'


    def setExtraParameters(self, param):
        if not BaseEndpoint.setExtraParameters(self, param): return False
        if 'timezone' in param: self._timeZone = param['timezone']
        if 'language' in param: self._language = param['language']
        return True

    def probeModel(self):
        '''Sondea el modelo específico del teléfono Grandstream

        Para sondear el modelo específico se intenta primero una sesión telnet. El 
        banner de inicio de sesión expone el modelo del teléfono. Si se rechaza la sesión telnet,
        se intenta invocar la URL del administrador mediante HTTP.
        '''
        bTelnetFailed = False
        try:
            telnet = TelnetClient()
            telnet.open(self._ip, timeout=5)
        except socket.timeout as e:
            logging.error('Endpoint %s@%s failed to telnet - timeout (%s)' %
                (self._vendorname, self._ip, str(e)))
            return
        except socket.error as e:
            logging.info('Endpoint %s@%s failed to telnet - %s. Trying HTTP...' %
                (self._vendorname, self._ip, str(e)))
            bTelnetFailed = True

        
        sModel = None
        # Si telnet no pudo conectarse, el modelo aún podría estar expuesto mediante HTTP
        if bTelnetFailed:
            try:
                # Intentar detectar GXP2200 o similar
                conn = http.client.HTTPConnection(self._ip, timeout=_webclient.DEFAULT_TIMEOUT)
                conn.request('GET', '/manager?action=product&time=0')
                response = conn.getresponse()
                htmlbody = _webclient.read_text(response)
                conn.close()
                if response.status == 200:
                    m = re.search(r'Product=(\w+)', htmlbody)
                    if m != None: sModel = m.group(1)

                # Intentar detectar un Elastix LXP200 con firmware actualizado
                try:
                    conn = http.client.HTTPConnection(self._ip, timeout=_webclient.DEFAULT_TIMEOUT)
                    conn.request('GET', '/cgi-bin/api.values.get?request=phone_model:1395')
                    response = conn.getresponse()
                    if response.status == 200:
                        jsonvars = self._parseBotchedJSONResponse(response)
                        if jsonvars != None and 'body' in jsonvars:
                            if '1395' in jsonvars['body'] and jsonvars['body']['1395'] == 'Elastix':
                                self._saveVendor('Elastix')
                            if 'phone_model' in jsonvars['body']:
                                sModel = jsonvars['body']['phone_model']
                                logging.info('Endpoint %s@%s connection correct, model - %s' %
                                              (self._vendorname, self._ip, sModel))
                    conn.close()
                except (http.client.HTTPException, ValueError):
                    # Ignorar el error 404 y las respuestas que no se pueden analizar
                    pass

            except Exception as e:
                pass
        else:
            try:
                idx, m, text = telnet.expect([r'Password:'], 10)
                telnet.close()
                
                # Se sabe que esto detecta GXV3140, GXP2120
                m = re.search(r'Grandstream (\S+)\s', text)
                if m != None:
                    sModel = m.group(1)
                
                # Si esto coincide, es un teléfono Elastix (Grandstream con otra marca)
                m = re.search(r'Elastix (\S+)\s', text)
                if m != None:
                    self._saveVendor('Elastix')
                    sModel = m.group(1)
            except socket.error as e:
                logging.error('Endpoint %s@%s connection failure - %s' %
                    (self._vendorname, self._ip, str(e)))
                return False
        
        if sModel != None: self._saveModel(sModel)

    def updateLocalConfig(self):
        '''Configuración de los endpoints Grandstream (local):

        El archivo cfgXXXXXXXXXXXX contiene la configuración SIP. Aquí 
        XXXXXXXXXXXX se reemplaza por la dirección MAC del teléfono en minúsculas. 
        Grandstream es especial porque el archivo no es de texto sino una codificación 
        binaria, que genera _encodeGrandstreamConfig().

        Para reiniciar el teléfono es necesario emitir el comando de AMI:
        Para GXP280, GXV3140, GXV3175: "sip notify cisco-check-cfg {$EXTENSION}"
        '''
        # Verificar que haya al menos una cuenta para configurar
        if len(self._accounts) <= 0:
            logging.error('Endpoint %s@%s has no accounts to configure' %
                (self._vendorname, self._ip))
            return False

        # Es necesario calcular la versión en minúsculas de la dirección MAC sin dos puntos
        sConfigFile = 'cfg' + (self._mac.replace(':', '').lower())
        sConfigPath = self._tftpdir + '/' + sConfigFile
        
        vars = self._hashTableGrandstreamConfig()

        try:
            self._writeContent(sConfigPath, self._encodeGrandstreamConfig(vars))
        except IOError as e:
            logging.error('Endpoint %s@%s failed to write configuration file - %s' %
                (self._vendorname, self._ip, str(e)))
            return False
        
        # Intentar enviar la configuración al teléfono mediante HTTP. Esto es necesario para
        # el aprovisionamiento estático
        if not self._enableStaticProvisioning(vars):
            return False
        
        # Verificar si hay al menos una extensión registrada. Esto es necesario
        # para que sip notify funcione
        if self._hasRegisteredExtension():
            # El GXV3175 quiere check-sync, no sys-control
            #self._amireboot('grandstream-check-cfg')
            self._amireboot('cisco-check-cfg')
        elif self._telnet_password != None and not self._rebootbytelnet():
            return False            
        elif self._ssh_password != None and not self._rebootbyssh():
            return False
        elif self._http_password != None and not self._rebootbyhttp():
            return False
        
        self._unregister()
        self._setConfigured()
        return True

    def _enableStaticProvisioning(self, vars):
        # Detectar qué tipo de interfaz HTTP se requiere
        staticProvImpls = [
            # Interfaz para firmware GXP140x más reciente: basada en JSON
            ('GXP140x JSON', '/cgi-bin/api.values.post', self._enableStaticProvisioning_GXP140x),
    
            # Interfaz para firmware BT200 antiguo o similar
            ('BT200', '/update.htm', self._enableStaticProvisioning_BT200),
    
            # Interfaz para firmware GXVxxxx o similar
            ('GXVxxxx', '/manager', self._enableStaticProvisioning_GXV),
    
            # Interfaz para firmware GXP1450 o similar
            ('GXP1450', '/cgi-bin/update', self._enableStaticProvisioning_GXP1450),
        ]

        # Un 404 significa "esta no es la interfaz, probar la siguiente"; cualquier otro error
        # aborta el aprovisionamiento.
        for impl in staticProvImpls:
            try:
                response = _webclient.urlopen('http://' + self._ip + impl[1])
                response.read()
                headers = response.info()
                if 'Content-Type' in headers:
                    if headers['Content-Type'] == 'text/plain' and impl[0] != 'GXVxxxx':
                        continue
                logging.info('Endpoint %s@%s appears to have %s interface...' %
                             (self._vendorname, self._ip, impl[0]))
                return impl[2](vars)
            except _webclient.HTTPError as e:
                if e.code != 404:
                    logging.error('Endpoint %s@%s failed to detect %s - %s' %
                        (self._vendorname, self._ip, impl[0], str(e)))
                    return False
            except (socket.error, http.client.HTTPException) as e:
                logging.error('Endpoint %s@%s failed to connect - %s' %
                    (self._vendorname, self._ip, str(e)))
                return False

        logging.warning('Endpoint %s@%s cannot identify HTTP interface, static provisioning might not work.' %
                        (self._vendorname, self._ip))
        return True

    def _parseBotchedJSONResponse(self, response):
        '''Analiza una respuesta JSON del teléfono. Lanza ValueError ante un JSON inválido.'''
        jsonvars = None
        body = _webclient.read_text(response)
        content_type = response.headers.get('Content-Type')
        if content_type:
            content_type = content_type.split(';', 1)[0].strip()
            if content_type != 'application/json':
                logging.error('Endpoint %s@%s GXP140x - api.values.post answered not application/json but %s' %
                    (self._vendorname, self._ip, content_type))
                return None
            jsonvars = json.loads(body)
        else:
            # Se ha descubierto que el GXP1400 viola el protocolo HTTP.
            # La respuesta de /cgi-bin/api.values.post inserta una cabecera shebang
            # antes de las cabeceras HTTP de la respuesta. Esto hace que
            # el análisis de cabeceras termine antes y el cuerpo quede precedido
            # por las cabeceras. Ahora hay que deshacer ese desorden.
            expectbody = False
            for s in body.splitlines():
                if not expectbody:
                    m = re.search(r'Content-Type: (\S+)', s)
                    if m != None:
                        if m.group(1) != 'application/json':
                            logging.error('Endpoint %s@%s GXP140x - api.values.post answered not application/json but %s' %
                                (self._vendorname, self._ip, m.group(1)))
                            return None
                    if s == '':
                        expectbody = True
                else:
                    # Esto espera que el cuerpo sea una única cadena JSON en una línea
                    jsonvars = json.loads(s)
                    break
        return jsonvars

    def _enableStaticProvisioning_BT200(self, vars):
        try:
            # Iniciar sesión en la interfaz
            cookiejar = http.cookiejar.CookieJar(http.cookiejar.DefaultCookiePolicy(rfc2965=True))
            opener = _webclient.cookie_opener(cookiejar)
            response = opener.open('http://' + self._ip + '/dologin.htm',
                urlencode({'Login' : 'Login', 'P2' : self._http_password, 'gnkey' : '0b82'}))
            body = _webclient.read_text(response)
            if 'dologin.htm' in body:
                logging.error('Endpoint %s@%s BT200 - dologin failed login' %
                    (self._vendorname, self._ip))
                return False

            # Forzar la versión de cookie a 0
            for cookie in cookiejar:
                cookie.version = 0
            
            response = opener.open('http://' + self._ip + '/update.htm',
                urlencode(vars) + '&gnkey=0b82')
            body = _webclient.read_text(response)
            if 'dologin.htm' in body:
                logging.error('Endpoint %s@%s BT200 - dologin failed to keep session' %
                    (self._vendorname, self._ip))
                return False

            return True
        except _webclient.HTTPError as e:
            logging.error('Endpoint %s@%s BT200 failed to send vars to interface - %s' %
                (self._vendorname, self._ip, str(e)))
            return False
        except (socket.error, http.client.HTTPException) as e:
            logging.error('Endpoint %s@%s BT200 failed to connect - %s' %
                (self._vendorname, self._ip, str(e)))
            return False

    def _enableStaticProvisioning_GXP140x(self, vars):
        try:
            # Iniciar sesión en la interfaz y obtener el SID. Verificar el Content-Type correcto
            cookiejar = http.cookiejar.CookieJar(http.cookiejar.DefaultCookiePolicy(rfc2965=True))
            opener = _webclient.cookie_opener(cookiejar)
            # El firmware actual (GXP16xx 1.0.7.x) responde 403 sin un Referer del mismo sitio
            opener.addheaders = [('Referer', 'http://' + self._ip + '/')]
            response = opener.open('http://' + self._ip + '/cgi-bin/dologin',
                urlencode({'password' : self._http_password}))
            body = _webclient.read_text(response)
            content_type = response.headers.get('Content-Type', '').split(';', 1)[0].strip()
            if content_type != 'application/json':
                logging.error('Endpoint %s@%s GXP140x - dologin answered not application/json but %s' %
                              (self._vendorname, self._ip, content_type))
                return False

            # Verificar el inicio de sesión exitoso y obtener el sid
            jsonvars = json.loads(body)
            if not ('body' in jsonvars and 'sid' in jsonvars['body']):
                logging.error('Endpoint %s@%s GXP140x - dologin failed login' %
                              (self._vendorname, self._ip))
                return False
            sid = jsonvars['body']['sid']

            # Enviar variables con el sid
            vars.update({'sid': sid})
            response = opener.open('http://' + self._ip + '/cgi-bin/api.values.post',
                urlencode(vars))

            jsonvars = self._parseBotchedJSONResponse(response)
            if jsonvars is None:
                logging.error('Endpoint %s@%s GXP140x - vars rejected by interface - empty answer' %
                              (self._vendorname, self._ip))
                return False

            if not ('response' in jsonvars and jsonvars['response'] == 'success'
                    and 'body' in jsonvars and 'status' in jsonvars['body'] and jsonvars['body']['status'] == 'right'):
                logging.error('Endpoint %s@%s GXP140x - vars rejected by interface - %s' %
                              (self._vendorname, self._ip, jsonvars.get('body')))
                return False

            return True
        except ValueError as e:
            logging.error('Endpoint %s@%s GXP140x received invalid JSON - %s' %
                          (self._vendorname, self._ip, str(e)))
            return False
        except _webclient.HTTPError as e:
            logging.error('Endpoint %s@%s GXP140x failed to send vars to interface - %s' %
                          (self._vendorname, self._ip, str(e)))
            return False
        except (socket.error, http.client.HTTPException) as e:
            logging.error('Endpoint %s@%s GXP140x failed to connect - %s' %
                          (self._vendorname, self._ip, str(e)))
            return False

    def _enableStaticProvisioning_GXV(self, vars):
        try:
            # Iniciar sesión en la interfaz
            opener = _webclient.cookie_opener()
            opener.addheaders = [
                ('User-Agent', 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_13_3) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/65.0.3325.162 Safari/537.36'),
            ]
            response = opener.open('http://' + self._ip + '/manager?' + urlencode({
                'action': 'login',
                'Username' : self._http_username,
                'Secret' : self._http_password,
                'time':     int(time.time())}))
            body = _webclient.read_text(response)
            if 'Error' in body:
                logging.error('Endpoint %s@%s GXV - dologin failed login' %
                    (self._vendorname, self._ip))
                return False

            # Para esta interfaz, las variables se traducen así: La
            # clave de origen de la forma Pxxxx produce una variable var-dddd donde
            # dddd es un contador. El valor correspondiente produce una variable
            # val-dddd con el mismo contador
            varcount = 0
            submitvars = {
                'action'    : 'put',
                'time'      :   int(time.time())
            }
            for pk in vars:
                varkey = 'var-' + ('%04d' % (varcount,))
                varval = 'val-' + ('%04d' % (varcount,))
                submitvars[varkey] = pk[1:]
                submitvars[varval] = vars[pk]
                varcount += 1
            response = opener.open('http://' + self._ip + '/manager?' + urlencode(submitvars))
            body = _webclient.read_text(response)
            if not ('Success' in body):
                logging.error('Endpoint %s@%s GXV - dologin failed to keep session' %
                    (self._vendorname, self._ip))
                return False

            # La programación de la agenda telefónica (action=putdownphbk) no se envía: se sabe
            # que causa problemas con el GXV3240.
            return True
        except http.client.HTTPException as e:
            logging.info('Endpoint %s@%s GXV failed to send vars to interface - %s' %
                (self._vendorname, self._ip, str(e)))
            return True
        except _webclient.HTTPError as e:
            logging.error('Endpoint %s@%s GXV failed to send vars to interface - %s' %
                (self._vendorname, self._ip, str(e)))
            return False
        except socket.error as e:
            logging.error('Endpoint %s@%s GXV failed to connect - %s' %
                (self._vendorname, self._ip, str(e)))
            return False

    def _enableStaticProvisioning_GXP1450(self, vars):
        try:
            # Iniciar sesión en la interfaz
            opener = _webclient.cookie_opener()
            response = opener.open('http://' + self._ip + '/cgi-bin/dologin',
                urlencode({'Login' : 'Login', 'P2' : self._http_password, 'gnkey' : '0b82'}))
            body = _webclient.read_text(response)
            if 'dologin' in body:
                logging.error('Endpoint %s@%s GXP1450 - dologin failed login' %
                    (self._vendorname, self._ip))
                return False

            response = opener.open('http://' + self._ip + '/cgi-bin/update',
                urlencode(vars) + '&gnkey=0b82')
            body = _webclient.read_text(response)
            if 'dologin' in body:
                logging.error('Endpoint %s@%s GXP1450 - dologin failed to keep session' %
                    (self._vendorname, self._ip))
                return False
            return True
        except (socket.error, http.client.HTTPException) as e:
            logging.error('Endpoint %s@%s GXP1450 failed to connect - %s' %
                (self._vendorname, self._ip, str(e)))
            return False

    def _rebootbytelnet(self):
        '''Inicia el reinicio del teléfono Grandstream mediante telnet'''
        try:
            telnet = TelnetClient()
            telnet.open(self._ip, timeout=10)
        except socket.timeout as e:
            logging.error('Endpoint %s@%s failed to telnet - timeout (%s)' %
                (self._vendorname, self._ip, str(e)))
            return False
        except socket.error as e:
            logging.error('Endpoint %s@%s failed to telnet - %s' %
                (self._vendorname, self._ip, str(e)))
            return False

        # El Grandstream GXV3175 necesita una espera de al menos 1 segundo con
        # el flujo abierto tras el comando de reinicio para que el comando de reinicio 
        # surta efecto. Dejamos que el timeout cierre el flujo telnet.
        telnetwaitmodels = ('GXV3140', 'GXV3175', 'GXP2120', 'GXP1400', 'GXP1405', 'GXP1450')
        deliberatetimeout = False
        
        # Intentar iniciar sesión en el telnet de administración
        try:
            #telnet.read_until('Login:')
            if self._telnet_username != None: telnet.write(self._telnet_username + '\r\n')
            telnet.read_until('Password:', 10)
            if self._telnet_password != None: telnet.write(self._telnet_password + '\r\n')

            # Esperar el prompt o el prompt de inicio de sesión
            idx, m, text = telnet.expect([r'Password:', r'>\s?'], 10)
            if idx == 0:
                telnet.close()
                logging.error('Endpoint %s@%s detected ACCESS DENIED on telnet connect' %
                              (self._vendorname, self._ip))
                return False
            else:
                if self._model in ('GXV3140', 'GXV3175'):
                    rebootcommand = 'reboot'
                else:
                    # El GXP280 acepta solo una 'r'
                    rebootcommand = 'reboot'
                telnet.write(rebootcommand + '\r\n')
                idx, m, text = telnet.expect([r'Rebooting', r'reboot'], 10)
                if self._model in telnetwaitmodels:
                    telnet.settimeout(1)
                    deliberatetimeout = True
                    logging.info('Endpoint %s@%s waiting 1 second for reboot to take effect' %
                        (self._vendorname, self._ip))
                    telnet.read_all()
                else:
                    # Para otros modelos, el reinicio surte efecto de inmediato
                    telnet.close()
        except socket.timeout as e:
            telnet.close()
            if not deliberatetimeout:
                logging.error('Endpoint %s@%s connection failure - %s' %
                    (self._vendorname, self._ip, str(e)))
                return False
        except socket.error as e:
            logging.error('Endpoint %s@%s connection failure - %s' %
                (self._vendorname, self._ip, str(e)))
            return False
        return True        

    def _rebootbyssh(self):
        '''Inicia el reinicio del teléfono Grandstream mediante ssh'''
        try:
            ssh = paramiko.SSHClient()
            # Los teléfonos regeneran su clave de host al restablecer de fábrica y no hay
            # lista de claves confiables contra la cual verificar: se aceptan claves desconocidas y se registra una
            # advertencia (WarningPolicy), como siempre hizo el configurador de endpoints.
            ssh.set_missing_host_key_policy(paramiko.WarningPolicy())
            ssh.connect(self._ip, username=self._ssh_username, password=self._ssh_password, allow_agent=False,look_for_keys=False, timeout=15)
            stdin, stdout, stderr = ssh.exec_command('reboot')            

            stdout.channel.settimeout(15)
            try:
                s = stdout.read()
                logging.info('Endpoint %s@%s - answer follows:\n%s' %
                    (self._vendorname, self._ip, s.decode('utf-8', 'replace'),))
            except socket.error as e:
                pass
            finally:
                ssh.close()
            return True

        except paramiko.AuthenticationException as e:
            logging.error('Endpoint %s@%s failed to authenticate ssh - %s (user %s)' %
                (self._vendorname, self._ip, str(e), self._ssh_username))
            return False
        except paramiko.SSHException as e:
            logging.warning('Endpoint %s@%s failed to authenticate ssh - %s (user %s)' %
                (self._vendorname, self._ip, str(e), self._ssh_username))
            return False
        except socket.error as e:
            logging.error('Endpoint %s@%s failed to connect - %s' %
                (self._vendorname, self._ip, str(e)))
            return False

    def _rebootbyhttp(self):
        try:
            conn = http.client.HTTPConnection(self._ip, timeout=_webclient.DEFAULT_TIMEOUT)
            conn.request('GET', '/cgi-bin/api-sys_operation?' +
                urlencode({'passcode': self._http_password, 'request': 'REBOOT'}))
            response = conn.getresponse()
            jsonvars = json.loads(_webclient.read_text(response))
            conn.close()
    
            if not ('response' in jsonvars and jsonvars['response'] == 'success'):
                logging.error('Endpoint %s@%s unimplemented reboot by HTTP' %
                              (self._vendorname, self._ip))
                return False
    
            return True
        except (ValueError, socket.error, http.client.HTTPException) as e:
            logging.error('Endpoint %s@%s failed to reboot by HTTP - %s' %
                (self._vendorname, self._ip, str(e)))
            return False

    def _hashTableGrandstreamConfig(self):
        stdvars = self._prepareVarList()
        
        # Quitar 'http://' del inicio de la cadena
        stdvars['phonesrv'] = stdvars['phonesrv'][7:]
        
        o = stdvars['server_ip'].split('.')
        vars = {
            'P6767' :   '0', # Actualización de firmware vía 0 - TFTP,  1 - HTTP, 2 - HTTPS
            'P192'  :   stdvars['server_ip'], # Ruta del servidor de firmware
            'P237'  :   stdvars['server_ip'], # Ruta del servidor de configuración
            'P212'  :   '0',            # Actualización de firmware. 0 - Actualización por TFTP,  1 - Actualización por HTTP.
            'P290'  :   '{ x+ | *x+ | *x | *xx*x+ }', # (específico del GXV3175) Cadena de dialplan

            'P30'   :   stdvars['server_ip'], # Servidor NTP
            'P64'   :   self._timeZone,
            'P144'  :   '0',    # ¿Permitir que DHCP 42 reemplace el servidor NTP?
            'P143'  :   '1',    # Permitir que DHCP reemplace el ajuste de zona horaria.

            'P8'    :   '0',            # DHCP=0 o estática=1
            'P41': o[0], 'P42': o[1], 'P43': o[2], 'P44': o[3], # Servidor TFTP
            
            'P330'  :   1,    # 0-Deshabilitar la descarga de agenda 1-HTTP 2-TFTP 3-HTTPS
            'P331'  :   stdvars['phonesrv'],
            'P332'  :   20,   # Minutos entre descargas de la agenda XML, o 0 para deshabilitar,
            
            'P1376' :   '1',  # Habilitar transferencia asistida automática
        
            # TODO: heredar el idioma del servidor
            'P1362' :   self._language, # Idioma de la pantalla del teléfono
        }
        
        # Hacer ajustes de variables por modelo
        self._updateVarsByModel(stdvars, vars)
        
        if not self._dhcp:
            vars.update({
                'P8'     :  '1',    # DHCP=0 o estática=1
            })
            if stdvars['static_ip'] != None:
                # Dirección IP
                o = stdvars['static_ip'].split('.')
                vars.update({'P9':  o[0], 'P10': o[1], 'P11': o[2], 'P12': o[3],})
            if stdvars['static_mask'] != None:
                # Máscara de subred
                o = stdvars['static_mask'].split('.')
                vars.update({'P13': o[0], 'P14': o[1], 'P15': o[2], 'P16': o[3],})
            if stdvars['static_gateway'] != None:
                # Gateway
                o = stdvars['static_gateway'].split('.')
                vars.update({'P17': o[0], 'P18': o[1], 'P19': o[2], 'P20': o[3],})
            if stdvars['static_dns1'] != None:
                # Servidor DNS 1
                o = stdvars['static_dns1'].split('.')
                vars.update({'P21': o[0], 'P22': o[1], 'P23': o[2], 'P24': o[3],})
            if stdvars['static_dns2'] != None:
                # Dirección IP
                o = stdvars['static_dns2'].split('.')
                vars.update({'P25': o[0], 'P26': o[1], 'P27': o[2], 'P28': o[3],})
        
        varmap = self._grandstreamvarmap()

        # Dejar en blanco todas las variables antes de asignarlas
        for i in range(0, min(len(varmap), stdvars['max_sip_accounts'])):
            vars[varmap[i]['enable']] = 0
            vars[varmap[i]['sipserver']] = stdvars['server_ip'] + ':' + str(stdvars['sip'][0].server_port)
            vars[varmap[i]['outboundproxy']] = stdvars['server_ip'] + ':' + str(stdvars['sip'][0].server_port)
            vars[varmap[i]['sipserver']] = stdvars['server_ip']
            vars[varmap[i]['outboundproxy']] = stdvars['server_ip']
            vars[varmap[i]['accountname']] = ''
            vars[varmap[i]['displayname']] = ''
            vars[varmap[i]['sipid']] = ''
            vars[varmap[i]['authid']] = ''
            vars[varmap[i]['secret']] = ''
            vars[varmap[i]['autoanswercallinfo']] = 1
            # Un servidor de respaldo dejado por una PBX anterior se registró a través
            # del proxy de salida de Tlania, falló y provocó el bloqueo del teléfono
            vars[varmap[i]['failoverserver']] = ''
        
        for i in range(0, min(len(varmap), len(stdvars['sip']))):
            vars[varmap[i]['enable']] = 1
            vars[varmap[i]['accountname']] = stdvars['sip'][i].description
            vars[varmap[i]['displayname']] = stdvars['sip'][i].description
            vars[varmap[i]['sipid']] = stdvars['sip'][i].extension
            vars[varmap[i]['authid']] = stdvars['sip'][i].account
            vars[varmap[i]['secret']] = stdvars['sip'][i].secret
        return vars

    # Se debe sobrescribir este método si el modelo del nuevo fabricante requiere
    # modificaciones adicionales de variables.
    def _updateVarsByModel(self, stdvars, vars):
        if self._model in ('GXP280',):
            vars.update({'P73' : '1'})  # Enviar DTMF. 8 - en audio, 1 - vía RTP, 2 - vía SIP INFO

        if self._model in ('GXP2160',):
            # Establecer el fondo de pantalla, solo si el administrador copió la imagen al directorio TFTP
            # (el paquete no la incluye: UL-058 E-4)
            if os.path.isfile(self._tftpdir + '/backgrounds/grandstream/gxp21xx.jpg'):
                vars.update({'P2916' : '1'})
                vars.update({'P2917' : 'tftp://' + stdvars['server_ip'] + '/backgrounds/grandstream/gxp21xx.jpg'})
            # Establecer el número de acceso al buzón de voz
            vars.update({'P33' : '*97'})

        if self._model in ('GXP1610', 'GXP1615', 'GXP1620', 'GXP1625', 'GXP1628', 'GXP1630'):
            # Establecer el número de acceso al buzón de voz
            vars.update({'P33' : '*97'})
 

    def _grandstreamvarmap(self): 
        varmap = [
            {'enable'               :   'P271', # Habilitar cuenta
             'accountname'          :   'P270', # Nombre de la cuenta
             'sipserver'            :   'P47',  # Servidor SIP
             'sipid'                :   'P35',  # ID de usuario SIP
             'authid'               :   'P36',  # ID de autenticación
             'secret'               :   'P34',  # Contraseña de autenticación
             'displayname'          :   'P3',   # Nombre visible (John Doe)
             'outboundproxy'        :   'P48',  # Proxy de salida
             'autoanswercallinfo'   :   'P298', # Habilitar respuesta automática por Call-Info
             'failoverserver'       :   'P2312', # Servidor SIP de respaldo
            },
            {'enable'               :   'P401', # Habilitar cuenta
             'accountname'          :   'P417', # Nombre de la cuenta
             'sipserver'            :   'P402', # Servidor SIP
             'sipid'                :   'P404', # ID de usuario SIP
             'authid'               :   'P405', # ID de autenticación
             'secret'               :   'P406', # Contraseña de autenticación
             'displayname'          :   'P407', # Nombre visible (John Doe)
             'outboundproxy'        :   'P403', # Proxy de salida
             'autoanswercallinfo'   :   'P438', # Habilitar respuesta automática por Call-Info
             'failoverserver'       :   'P2412', # Servidor SIP de respaldo
            },
            {'enable'               :   'P501', # Habilitar cuenta
             'accountname'          :   'P517', # Nombre de la cuenta
             'sipserver'            :   'P502', # Servidor SIP
             'sipid'                :   'P504', # ID de usuario SIP
             'authid'               :   'P505', # ID de autenticación
             'secret'               :   'P506', # Contraseña de autenticación
             'displayname'          :   'P507', # Nombre visible (John Doe)
             'outboundproxy'        :   'P503',  # Proxy de salida
             'autoanswercallinfo'   :   'P538', # Habilitar respuesta automática por Call-Info
             'failoverserver'       :   'P2512', # Servidor SIP de respaldo
            },
            {'enable'               :   'P601', # Habilitar cuenta
             'accountname'          :   'P617', # Nombre de la cuenta
             'sipserver'            :   'P602', # Servidor SIP
             'sipid'                :   'P604', # ID de usuario SIP
             'authid'               :   'P605', # ID de autenticación
             'secret'               :   'P606', # Contraseña de autenticación
             'displayname'          :   'P607', # Nombre visible (John Doe)
             'outboundproxy'        :   'P603', # Proxy de salida
             'autoanswercallinfo'   :   'P638', # Habilitar respuesta automática por Call-Info
             'failoverserver'       :   'P2612', # Servidor SIP de respaldo
            },
            {'enable'               :   'P1701',# Habilitar cuenta
             'accountname'          :   'P1717',# Nombre de la cuenta
             'sipserver'            :   'P1702',# Servidor SIP
             'sipid'                :   'P1704',# ID de usuario SIP
             'authid'               :   'P1705',# ID de autenticación
             'secret'               :   'P1706',# Contraseña de autenticación
             'displayname'          :   'P1707',# Nombre visible (John Doe)
             'outboundproxy'        :   'P1703',# Proxy de salida
             'autoanswercallinfo'   :   'P1738',# Habilitar respuesta automática por Call-Info
             'failoverserver'       :   'P2712', # Servidor SIP de respaldo
            },
            {'enable'               :   'P1801',# Habilitar cuenta
             'accountname'          :   'P1817',# Nombre de la cuenta
             'sipserver'            :   'P1802',# Servidor SIP
             'sipid'                :   'P1804',# ID de usuario SIP
             'authid'               :   'P1805',# ID de autenticación
             'secret'               :   'P1806',# Contraseña de autenticación
             'displayname'          :   'P1807',# Nombre visible (John Doe)
             'outboundproxy'        :   'P1803',# Proxy de salida
             'autoanswercallinfo'   :   'P1838',# Habilitar respuesta automática por Call-Info
             'failoverserver'       :   'P2812', # Servidor SIP de respaldo
            },
        ]
        
        return varmap

    def _encodeGrandstreamConfig(self, vars):
        # Codificar las variables de configuración. La gnkey debe ser el último elemento
        # para evitar que otras variables vayan seguidas de un byte nulo.
        payload = (urlencode(vars) + '&gnkey=0b82').encode('utf-8')
        if (len(payload) & 1) != 0:
            payload += b'\x00'

        # Calcular la longitud del bloque en palabras, más la suma de verificación
        length = 8 + len(payload) // 2
        binmac = bytes.fromhex(self._mac.replace(':', '').lower())

        # La suma de verificación hace que la suma de todas las palabras de 16 bits del bloque, incluido el
        # separador CRLFCRLF, sea igual a 0 módulo 0x10000.
        bindata = struct.pack('>LH6s', length, 0, binmac) + b'\x0d\x0a\x0d\x0a' + payload
        wordsize = len(bindata) // 2
        checksum = (0x10000 - (sum(struct.unpack('>' + str(wordsize) + 'H', bindata)) & 0xFFFF)) & 0xFFFF
        bindata = struct.pack('>LH6s', length, checksum, binmac) + b'\x0d\x0a\x0d\x0a' + payload

        return bindata  
