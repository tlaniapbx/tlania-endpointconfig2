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
import hashlib
import re
import socket
import http.client
import http.cookiejar
from tlania.BaseEndpoint import BaseEndpoint
from tlania.telnetclient import TelnetClient
from tlania.vendor import _webclient
from tlania.vendor._webclient import urlencode

SIP_TECHS = ('sip', 'pjsip')

class Endpoint(BaseEndpoint):
    def __init__(self, amipool, dbpool, sServerIP, sIP, mac):
        BaseEndpoint.__init__(self, 'Atcom', amipool, dbpool, sServerIP, sIP, mac)
        self._bridge = False
        self._timeZone = 12
        self._firmware = 2  # Asumir firmware nuevo

    def setExtraParameters(self, param):
        if not BaseEndpoint.setExtraParameters(self, param): return False
        if 'bridge' in param: self._bridge = param['bridge']
        if 'timezone' in param: self._timeZone = param['timezone']
        return True

    def probeModel(self):
        '''Sondea el modelo específico del teléfono Atcom

        Para sondear el modelo específico se inicia una sesión telnet. Si lo primero
        que pregunta el teléfono es 'Password:', es un AT320. De lo contrario,
        se inicia sesión con las credenciales predeterminadas y se revisa el indicador. El indicador
        predeterminado contiene el modelo del teléfono.
        '''
        telnet = None
        try:
            telnet = TelnetClient()
            telnet.open(self._ip, timeout=5)
        except socket.timeout as e:
            logging.error('Endpoint %s@%s failed to telnet - timeout (%s)' %
                (self._vendorname, self._ip, str(e)))
            return
        except socket.error as e:
            logging.warning('Endpoint %s@%s failed to telnet - %s' %
                (self._vendorname, self._ip, str(e)))
            telnet = None

        sModel = None
        if telnet != None:
            try:
                idx, m, text = telnet.expect([r'Password:', r'Login:'], 10)
                if idx == 0:
                    # Este es un AT320: no hace falta ir más lejos
                    sModel = 'AT320'
                    telnet.close()
                else:
                    # Intentar el inicio de sesión con las credenciales por defecto
                    telnet.write('admin\r\n') # Username
                    telnet.write('admin\r\n') # Password
                    idx, m, text = telnet.expect([r'Login:', r'# '], 10)
                    telnet.close()
                    if idx == 0:
                        # Falló el inicio de sesión: las credenciales cambiaron respecto a las de fábrica
                        return False
                    else:
                        m = re.search(r'(AT\d+)# ', text)
                        if m == None:
                            # No se pudo identificar el prompt por defecto
                            return False
                        elif not m.group(1) in ('AT530', 'AT610', 'AT620', 'AT640'):
                            # Modelo de teléfono no soportado
                            return False
                        else:
                            sModel = m.group(1)
            except socket.error as e:
                logging.error('Endpoint %s@%s connection failure - %s' %
                    (self._vendorname, self._ip, str(e)))
                return False
        else:
            # Si telnet falló, podría ser un teléfono AT800
            try:
                conn = http.client.HTTPConnection(self._ip, timeout=_webclient.DEFAULT_TIMEOUT)
                conn.request('GET', '/index.asp')
                resp = conn.getresponse()
                htmlbody = _webclient.read_text(resp)
                conn.close()
                m = re.search(r'Product Name : .+?>(\w+)<', htmlbody)
                if m != None: sModel = m.group(1)
            except (socket.error, http.client.HTTPException) as e:
                logging.error('Endpoint %s@%s connection failure - %s' %
                    (self._vendorname, self._ip, str(e)))
                return False

        if sModel != None: self._saveModel(sModel)

    def updateLocalConfig(self):
        '''Configuración de los endpoints ATCOM

        Para el modelo AT320 es necesario conectarse al teléfono por telnet y
        emitir una serie de comandos para establecer la dirección de registro.

        Para los modelos AT530 y posteriores debe crearse un archivo en el directorio TFTP
        de la plataforma (dir.tftp_root), llamado atcXXXXXXXXXXXX.cfg, donde XXXXXXXXXXXX es la
        dirección MAC en minúsculas de la interfaz Ethernet del teléfono. Este archivo contiene los parámetros
        de conexión del teléfono. Hay una cadena de versión al inicio del
        archivo, que debe establecerse en un valor mayor que la cadena de versión almacenada
        en el teléfono. Para obtener la cadena de versión actual es necesario
        emitir una serie de peticiones HTTP al teléfono.'''

        # Verificar que haya al menos una cuenta para configurar
        if len(self._accounts) <= 0:
            logging.error('Endpoint %s@%s has no accounts to configure' %
                (self._vendorname, self._ip))
            return False

        if self._model in ('AT800',):
            r = self._updateLocalConfig_AT800()
        elif self._model == 'AT320':
            r = self._updateLocalConfig_AT320()
        else:
            r = self._updateLocalConfig_AT530()
        if r:
            self._unregister()
            self._setConfigured()
        return r

    def _updateLocalConfig_AT320(self):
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

        try:
            # Intentar iniciar sesión en el telnet de administración
            telnet.read_until('Password:', 10)
            if self._telnet_username != None: telnet.write(self._telnet_username + '\r\n')
            if self._telnet_password != None: telnet.write(self._telnet_password + '\r\n')

            # Esperar el prompt o el prompt de contraseña
            idx, m, text = telnet.expect([r'Password:', r'P:\\>'], 10)
            if idx == 0:
                telnet.close()
                logging.error('Endpoint %s@%s detected ACCESS DENIED on telnet connect' %
                    (self._vendorname, self._ip))
                return False
            else:
                # Lamentablemente, la implementación de telnet del AT320, defectuosa,
                # no puede manejar la recepción de todos los comandos requeridos
                # de una vez en un solo paquete de red. Si se
                # intenta, el AT320 solo responderá al primer comando y
                # descartará todos los demás. Para sortearlo, se crea una cola de
                # comandos, de modo que se le entreguen al
                # teléfono uno por uno, verificando entre ellos si el teléfono está
                # listo para el siguiente comando.

                # Este modelo de teléfono admite una sola cuenta
                extension = self._accounts[0]

                # Programar los parámetros del teléfono
                telnetQueue = [
                    'set codec1 2',                     # g711u
                    'set ringtype 2',                   # definido por el usuario
                    'set service 1',                    # enable
                    'set phonenumber ' + extension.account,
                    'set account ' + extension.account,
                    'set pin ' + extension.secret
                    ]
                if extension.tech in SIP_TECHS:
                    telnetQueue += [
                        'set servicetype 13',               #sipphone
                        'set sipproxy ' + self._serverip,
                        'set domain ' + self._serverip,
                        'set dtmf 1',
                        'set outboundproxy 1'
                        ]
                else:
                    telnetQueue += [
                        'set serviceaddr ' + self._serverip,
                        'set localport 4569'
                        ]

                # Programar los parámetros de red
                if self._dhcp:
                    telnetQueue += ['set iptype 1']
                else:
                    telnetQueue += [
                        'set iptype 0',
                        'set ip ' + self._static_ip,
                        'set subnetmask ' + self._static_mask
                        ]
                    if self._static_gw != None:
                        telnetQueue += ['set router ' + self._static_gw ]
                    else:
                        telnetQueue += ['set router 0.0.0.0']
                    if self._static_dns1 != None:
                        telnetQueue += ['set dns ' + self._static_dns1 ]
                    else:
                        telnetQueue += ['set dns 0.0.0.0']
                    if self._static_dns2 != None:
                        telnetQueue += ['set dns2 ' + self._static_dns2 ]
                    else:
                        telnetQueue += ['set dns2 0.0.0.0']

                telnetQueue += ['set sntpip ' + self._serverip, 'write']

                # Escribir todos los comandos
                for cmd in telnetQueue:
                    telnet.write(cmd + '\r\n')
                    idx, m, text = telnet.expect([r'P:\\>', r'rebooting...'], 10)
                telnet.close()
                if idx == 1:
                    # El último comando se emitió correctamente
                    return True
                else:
                    logging.error('Endpoint %s@%s fell out of sync' % (self._vendorname, self._ip))
                    return False
        except socket.error as e:
            logging.error('Endpoint %s@%s connection failure - %s' %
                (self._vendorname, self._ip, str(e)))
            return False
        return True

    def _updateLocalConfig_AT530(self):
        ''' Configuración local para el AT530 y posteriores
        El AT530 y posteriores usan un servidor web que solo entiende HTTP/1.1, no
        HTTP/1.0. Además, el servidor necesita el encabezado Connection: keep-alive
        (aunque se supone que keep-alive es el valor predeterminado de HTTP/1.1),
        y todas las peticiones deben realizarse en la misma conexión TCP, si
        es posible. No seguir estas reglas produce una salida
        truncada.

        En algunas versiones del firmware del AT610, si el teléfono ya se ha
        configurado antes y se intenta obtener config.txt para
        consultar el número de versión actual, la petición se queda colgada durante mucho
        tiempo (más de 5 minutos). Como solo se necesita el número de versión, no
        la configuración completa, se intenta obtener algunas páginas conocidas que
        exponen el número de versión actual, que no se cuelgan, antes de recurrir
        al archivo config.txt.

        Además, en versiones antiguas del firmware del AT610 (2011 o anteriores),
        el teléfono a veces se niega a aplicar un archivo de configuración, aunque
        tenga un número de versión mayor que el que anunció el
        teléfono. Este problema ocurre de forma intermitente y es un error conocido del firmware.
        La única solución para este error es una actualización del firmware.

        Las versiones muy antiguas del firmware del AT530 usan un formato de configuración
        ligeramente distinto al de las versiones más nuevas. El firmware antiguo se puede identificar porque
        expone el nonce en /right.htm en lugar de en /.
        '''
        configVersion = self._fetchOldConfigVersion()
        if configVersion == None: return False
        logging.info('Endpoint %s@%s previous config version is %s' %
            (self._vendorname, self._ip, configVersion))
        t = str(int(''.join(configVersion.split('.'))) + 1)
        configVersion = t[:1] + '.' + t[1:]
        logging.info('Endpoint %s@%s new config version is %s' %
            (self._vendorname, self._ip, configVersion))

        # Es necesario calcular la versión en minúsculas de la dirección MAC sin dos puntos
        sConfigFile = 'atc' + (self._mac.replace(':', '').lower()) + '.cfg'
        self._writeAtcom530Template(configVersion, sConfigFile, 'Atcom_local_530_v' + str(self._firmware) + '.tpl')

        # Forzar la descarga de la nueva configuración seguida de un reinicio
        return self._transferConfig2Phone(sConfigFile)

    def _transferConfig2Phone(self, sConfigFile):
        '''Transfiere el archivo de configuración al teléfono Atcom (AT530 o posterior) '''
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

        # Intentar iniciar sesión en el telnet de administración
        try:
            telnet.read_until('Login:', 10)
            if self._telnet_username != None: telnet.write(self._telnet_username + '\r\n')
            #telnet.read_until('Password:')
            if self._telnet_password != None: telnet.write(self._telnet_password + '\r\n')

            # Esperar el prompt o el prompt de inicio de sesión
            idx, m, text = telnet.expect([r'Login:', r'# '], 10)
            if idx == 0:
                telnet.close()
                logging.error('Endpoint %s@%s detected ACCESS DENIED on telnet connect' %
                    (self._vendorname, self._ip))
                return False
            else:
                telnet.write('download tftp -ip ' + self._serverip + ' -file ' + sConfigFile + '\r\n')
                idx, m, text = telnet.expect([r'# '], 10)
                if 'failed' in text:
                    logging.error('Endpoint %s@%s failed to retrieve new config' % (self._vendorname, self._ip))
                    return False

                # Escribir todos los comandos
                telnetQueue = [
                    'save',
                    'reload'
                ]
                for cmd in telnetQueue:
                    telnet.write(cmd + '\r\n')
                    idx, m, text = telnet.expect([r'# ', r'reload'], 10)
                telnet.close()
                if 'reload' in text:
                    # El último comando se emitió correctamente
                    return True
                else:
                    logging.error('Endpoint %s@%s fell out of sync' % (self._vendorname, self._ip))
                    return False
        except socket.error as e:
            logging.error('Endpoint %s@%s connection failure - %s' %
                (self._vendorname, self._ip, str(e)))
            return False

    def _fetchOldConfigVersion(self, customList = None):
        '''Abre una conexión a la interfaz web para obtener la configuración actual '''
        # Probar la siguiente URL donde podría encontrarse la versión de la configuración
        if customList == None:
            listaConfigVersion = (
                '/autoprovision.htm',    # AT610
                '/autoupdate.htm',       # AT530
                '/config.htm',          # Fanvil x6
                '/default_user_config.txt',       #Fanvil X6
                '/config.txt'            # Se coloca al final porque es propenso a cuelgues en el AT610
            )
        else:
            listaConfigVersion = customList

        htmlres = self._fetchAtcomAuthenticatedPage(listaConfigVersion)
        if htmlres == None: return None
        resource, htmlbody = htmlres
        if (resource == '/config.txt') or (resource == '/default_user_config.txt'):
            regexp = r'<<VOIP CONFIG FILE>>Version:([2-9]{1}\.[0-9]{4})'
        else:
            regexp = r'Current( Config)? Version.*?([2-9]{1}\.[0-9]{4})'
        m = re.search(regexp, htmlbody, re.DOTALL)
        if m == None:
            logging.error('Endpoint %s@%s failed to locate config version in HTTP response' %
                (self._vendorname, self._ip))
            logging.debug('Endpoint %s@%s config version response follows: %s' %
                (self._vendorname, self._ip, htmlbody))
            return None
        if (resource == '/config.txt') or (resource == '/default_user_config.txt'):
            return m.group(1)
        return m.group(2)

    def _fetchAtcomCookies(self):
        '''Hace GET / en una petición aparte y devuelve las cookies que establece.

        El firmware más nuevo entrega el nonce de inicio de sesión como una cookie "auth" en lugar
        de un campo oculto de formulario.
        '''
        cookiejar = http.cookiejar.CookieJar()
        try:
            _webclient.cookie_opener(cookiejar).open('http://' + self._ip).read()
        except (socket.error, http.client.HTTPException) as e:
            logging.warning('Endpoint %s@%s failed to fetch HTTP cookies - %s' %
                (self._vendorname, self._ip, str(e)))
        return dict((cookie.name, cookie.value) for cookie in cookiejar)

    def _setupAtcomAuthentication(self):
        myhttp = http.client.HTTPConnection(self._ip, timeout=_webclient.DEFAULT_TIMEOUT)

        m = None
        noncesources = ('/', '/', '/right.htm')
        for noncesource in noncesources:
            myhttp.request('GET', noncesource, None, {'Connection' : 'keep-alive'})
            resp = myhttp.getresponse()
            htmlbody = _webclient.read_text(resp)
            mcookie = self._fetchAtcomCookies()
            if not resp.status in (200, 404):
                logging.error('Endpoint %s@%s failed to fetch nonce for HTTP configuration - got response code %s' %
                    (self._vendorname, self._ip, resp.status))
                myhttp.close()
                return (None, None)
            elif resp.status == 200:
                m = re.search(r'<input type="hidden" name="nonce" value="([0-9a-zA-Z]+)">', htmlbody)
                if m == None:
                    if 'auth' in mcookie:
                        m = re.search('(.*)', mcookie['auth'])
                    break


        if m == None:
            logging.error('Endpoint %s@%s failed to locate nonce in HTTP response' %
                (self._vendorname, self._ip))
            myhttp.close()
            return (None, None)
        nonce = m.group(1)
        # Identificar el firmware
        if noncesource == '/right.htm': self._firmware = 1 # Firmware antiguo

        # Simular un POST para permitir obtener el resto del contenido
        extraheaders = {
            'Connection' : 'keep-alive',
            'Cookie' : 'auth=' + nonce,
            'Content-Type' : 'application/x-www-form-urlencoded'
        }

        hashed_string = ':'.join((self._http_username, self._http_password, nonce)).encode('utf-8')

        postvars = {
            'encoded'   :   self._http_username + ':' +
                hashlib.md5(hashed_string).hexdigest(),
            'nonce'     :   nonce,
            'goto'      :   'Logon',
            'URL'       :   '/'
        }
        postdata = urlencode(postvars)
        myhttp.request('POST', noncesource, postdata, extraheaders)
       
        resp = myhttp.getresponse()
        if resp.status != 200:
            logging.error('Endpoint %s@%s failed to fetch login result - got response code %s' %
                (self._vendorname, self._ip, resp.status))
            myhttp.close()
            return (None, None)
        htmlbody = _webclient.read_text(resp)
        return (myhttp, nonce)

    def _cleanupAtcomAuthentication(self, http, nonce):
        # Página obtenida, cerrar sesión de la interfaz HTTP
        extraheaders = {
            'Connection' : 'keep-alive',
            'Cookie' : 'auth=' + nonce,
            'Content-Type' : 'application/x-www-form-urlencoded'
        }
        http.request('POST', '/LogOut.htm', 'DefaultLogout=Logout', extraheaders)
        resp = http.getresponse()
        htmlbody = _webclient.read_text(resp)
        if resp.status != 200:
            logging.error('Endpoint %s@%s failed to logout from phone - got response code %s' %
                (self._vendorname, self._ip, resp.status))
            http.close()
            return False
        else:
            if 'No Post Handler' in htmlbody:
                logging.warning(
                    'Endpoint %s@%s phone lacks handler for LogOut.htm - HTTP '\
                    'login might only work a limited number of times.' %
                    (self._vendorname, self._ip))

        http.close()
        return True

    def _fetchAtcomAuthenticatedPage(self, urlsProbe):
        '''Obtiene la primera página de la lista de URL bajo autenticación '''
        htmlres = None
        try:
            http, nonce = self._setupAtcomAuthentication()
            if http == None: return None

            for resource in urlsProbe:
                http.request('GET', resource, None, {'Connection' : 'keep-alive', 'Cookie' : 'auth=' + nonce})
                resp = http.getresponse()
                htmlbody = _webclient.read_text(resp)
                if resp.status == 200:
                    htmlres = (resource, htmlbody)
                    break
                if resp.status != 404:
                    logging.error('Endpoint %s@%s failed to fetch config resource - got response code %s' %
                        (self._vendorname, self._ip, resp.status))
                    http.close()
                    return None

            if not self._cleanupAtcomAuthentication(http, nonce):
                return None

            return htmlres
        except (socket.error, http.client.HTTPException) as e:
            logging.error('Endpoint %s@%s failed to connect - %s' %
                    (self._vendorname, self._ip, str(e)))
            return None

    def _writeAtcom530Template(self, configVersion, sConfigFile, sTemplate, extraVars=None):
        sConfigPath = self._tftpdir + '/' + sConfigFile

        # Este código asume que todos los Atcom admiten como máximo 1 cuenta iax2
        vars = self._prepareVarList()
        vars.update({
            'enable_bridge'     :   int(self._bridge),
            'time_zone'         :   self._timeZone,
            'config_filename'   :   sConfigFile,
            'version_cfg'       :   configVersion,
            'default_protocol'  :   2,
            'iax2'              :   None,
            'model'             :   self._model,
        })
        if self._accounts[0].tech in SIP_TECHS: vars['default_protocol'] = 2
        if self._accounts[0].tech == 'iax2': vars['default_protocol'] = 4
        for extension in self._accounts:
            if extension.tech == 'iax2' and vars['iax2'] == None:
                vars['iax2'] = extension
        if extraVars: vars.update(extraVars)
        self._writeTemplate(sTemplate, vars, sConfigPath)

    def _updateLocalConfig_AT800(self):
        ''' Configuración local para el AT800
        El AT800 usa un archivo de configuración XML. Para este teléfono basta
        con generar el contenido XML y luego enviarlo con POST a una URL especial del
        teléfono, sin autenticación. Si tiene éxito, el teléfono se reinicia
        de inmediato.
        '''
        xmlcontent = self._getAtcom800Template()
        try:
            status = True

            boundary = '------------------ENDPOINTCONFIG'
            postdata = _webclient.multipart_body(boundary, [
                (['Content-Disposition: form-data; name="configfile"; filename="config.xml"',
                  'Content-Type: text/xml'],
                 xmlcontent),
            ])
            conn = http.client.HTTPConnection(self._ip, timeout=_webclient.DEFAULT_TIMEOUT)
            conn.request('POST', '/goform/submit_upload_configfile', postdata,
                { 'Content-Type' : ' multipart/form-data; boundary=' + boundary })
            resp = conn.getresponse()
            htmlbody = _webclient.read_text(resp)
            if resp.status != 200:
                logging.error('Endpoint %s@%s failed to post configuration - got response code %s' %
                    (self._vendorname, self._ip, resp.status))
                status = False
            elif not ('Upload Successfully' in htmlbody):
                logging.error('Endpoint %s@%s failed to post configuration - unknown body follows: %s' %
                    (self._vendorname, self._ip, htmlbody))
                status = False
            conn.close()
            return status
        except (socket.error, http.client.HTTPException) as e:
            logging.error('Endpoint %s@%s failed to connect - %s' %
                    (self._vendorname, self._ip, str(e)))
            return False

    def _getAtcom800Template(self):
        vars = self._prepareVarList()
        vars.update({
            'enable_bridge'     :   int(self._bridge),
            'time_zone'         :   self._timeZone,
        })
        return self._fetchTemplate('Atcom_local_800.tpl', vars)
