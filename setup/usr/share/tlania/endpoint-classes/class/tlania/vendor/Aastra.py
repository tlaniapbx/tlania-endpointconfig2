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
import re
import tlania.BaseEndpoint
import socket
import http.client
from tlania.BaseEndpoint import BaseEndpoint
from tlania.vendor import _webclient
from tlania.vendor._webclient import urlencode

class Endpoint(BaseEndpoint):
    _global_serverip = None
    
    def __init__(self, amipool, dbpool, sServerIP, sIP, mac):
        BaseEndpoint.__init__(self, 'Aastra', amipool, dbpool, sServerIP, sIP, mac)
        if Endpoint._global_serverip == None:
            Endpoint._global_serverip = sServerIP
        elif Endpoint._global_serverip != sServerIP:
            logging.warning(('global server IP is %s but endpoint %s requires ' +
                'server IP %s - this endpoint might not work correctly.') %
                (Endpoint._global_serverip, sIP, sServerIP))

    def probeModel(self):
        '''Sondea el modelo específico del teléfono Aastra

        La interfaz web de administración de Aastra usa autenticación Basic para el control
        de acceso. El realm de autenticación expone el modelo del teléfono así:
        
        HTTP/1.1 401 Unauthorized
        Server: Aragorn
        WWW-Authenticate: Basic realm="Aastra 6757i"
        Connection: close
        Content-Length: 745
        Content-Type: text/html
        
        '''
        sModel = None
        try:
            # No se espera que esto tenga éxito. Solo interesa la excepción.
            _webclient.urlopen('http://' + self._ip + '/')
        except _webclient.HTTPError as e:
            if e.code == 401 and 'WWW-Authenticate' in e.headers:
                m = re.search(r'realm="Aastra (.+)"', e.headers['WWW-Authenticate'])
                if m != None:
                    sModel = m.group(1)
                else:
                    self._http_username = 'admin'
                    self._http_password = '22222'
                    opener = _webclient.auth_opener('http://' + self._ip + '/',
                        self._http_username, self._http_password)
                    try:
                        response = opener.open('http://' + self._ip + '/sysinfo.html')
                        htmlbody = _webclient.read_text(response)
                        #  <TR>
                        #    <TD style="BORDER-BOTTOM: 1px dashed">Platform</TD>
                        #    <TD style="BORDER-BOTTOM: 1px dashed">9112i Revision 0</TD></TR>
                        #  <TR>
                        m = re.search(r'Platform</TD>.*?<TD.*?>(\w+)', htmlbody, re.IGNORECASE | re.DOTALL)
                        if m != None:
                            sModel = m.group(1)
                    except Exception as e:
                        pass
        except Exception as e:
            pass
        
        if sModel != None: self._saveModel(sModel)

    @staticmethod
    def updateGlobalConfig(serveriplist, amipool, endpoints):
        '''Configuración de los endpoints Aastra (global)

        La definición SIP global va en aastra.cfg del directorio TFTP de la plataforma
        (dir.tftp_root). Aunque su
        contenido es muy parecido a la configuración de cada teléfono y también define
        un servidor SIP, este archivo debe existir y tener una configuración "válida" (aunque redundante),
        o el teléfono se negará a arrancar.
        '''
        vars = {'server_ip' : Endpoint._global_serverip}
        try:
            sConfigFile = 'aastra.cfg'
            sConfigPath = tlania.BaseEndpoint.TFTP_DIR + '/' + sConfigFile
            BaseEndpoint._writeTemplate('Aastra_global_cfg.tpl', vars, sConfigPath)
            return True
        except IOError as e:
            logging.error('Failed to write global config for Aastra - %s' % (str(e),))
            return False
        
    def updateLocalConfig(self):
        '''Configuración de los endpoints Aastra (local)

        El archivo XXXXXXXXXXXX.cfg contiene la configuración SIP en texto plano. Aquí
        XXXXXXXXXXXX se reemplaza por la dirección MAC del teléfono en MAYÚSCULAS.

        Para reiniciar el teléfono es necesario emitir el comando de AMI:
        sip notify aastra-check-cfg {$IP}. Verificado con Aastra 57i y 6757i.
        '''
        # Verificar que haya al menos una cuenta para configurar
        if len(self._accounts) <= 0:
            logging.error('Endpoint %s@%s has no accounts to configure' %
                (self._vendorname, self._ip))
            return False

        # Es necesario calcular la versión en MAYÚSCULAS de la dirección MAC sin dos puntos
        sConfigFile = (self._mac.replace(':', '').upper()) + '.cfg'
        sConfigPath = self._tftpdir + '/' + sConfigFile
        vars = self._prepareVarList()
        try:
            self._writeTemplate('Aastra_local_cfg.tpl', vars, sConfigPath)
        except IOError as e:
            logging.error('Endpoint %s@%s failed to write configuration file - %s' %
                (self._vendorname, self._ip, str(e)))
            return False

        if not self._enableStaticProvisioning():
            return False
        
        # Reiniciar el teléfono.
        self._amireboot('aastra-check-cfg')
        self._unregister()
        self._setConfigured()
        return True

    def _enableStaticProvisioning(self):
        # El firmware de Aastra tiene estado, de una forma molesta. Enviar simplemente
        # un POST a la URL de autoaprovisionamiento desde la configuración de fábrica solo
        # devolverá un 200 OK con un mensaje para visitar sysinfo.html, y los ajustes
        # NO se aplicarán.
        # Para aplicar realmente los ajustes, se requiere hacer un GET ficticio
        # a /sysinfo.html, descartar lo que devuelva, y solo entonces
        # realizar el POST.
        # Además, la pila TCP/IP y HTTP del Aastra 6739i tiene errores.
        # Al hacer un POST, el firmware quiere el final de las cabeceras y
        # el inicio del cuerpo en el mismo paquete TCP/IP. Si están en 
        # paquetes distintos, la petición se cuelga. Por la forma en que funciona urllib, 
        # introduce un vaciado entre ambos, lo que provoca ese cuelgue. 
        # Por lo tanto, la petición POST completa debe armarse y enviarse manualmente
        # como una sola escritura.
        if not self._doAuthGet('/sysinfo.html'):
            return False

        # Establecer el servidor Elastix como el servidor de aprovisionamiento
        postvars = {
            'protocol'      :   'TFTP',
            'tftp'          :   self._serverip,
            'tftppath'      :   '',            
            'alttftp'       :   self._serverip,
            'alttftppath'   :   '',
            'usealttftp'    :   '1',
            'ftpserv'       :   '',
            'ftppath'       :   '',
            'ftpuser'       :   '',
            'ftppass'       :   '',
            'httpserv'      :   '',
            'httppath'      :   '',
            'httpport'      :   80,
            'httpsserv'     :   '',
            'httpspath'     :   '',
            'httpsport'     :   80,
            'autoResyncMode':   0,
            'autoResyncTime':   '00:00',
            'maxDelay'      :   15,
            'days'          :   0,
            'postList'      :   self._serverip,
        }
        postbody = urlencode(postvars)
        urlpath = '/configurationServer.html'
        postrequest = (\
            'POST %s HTTP/1.1\r\n' +\
            'Host: %s\r\n' +\
            'Connection: close\r\n' +\
            'Accept-Encoding: identity\r\n' +\
            'Authorization: %s\r\n' +\
            'Content-length: %d\r\n' +\
            'Content-type: application/x-www-form-urlencoded\r\n' +\
            '\r\n%s') % (urlpath, self._ip, _webclient.basic_auth_value(self._http_username, self._http_password), len(postbody), postbody)
        try:
            sock = socket.create_connection((self._ip, 80), _webclient.DEFAULT_TIMEOUT)
            try:
                sock.sendall(postrequest.encode('utf-8'))

                # En lugar de analizar la respuesta yo mismo, creo una instancia de
                # HTTPResponse. Sin embargo, begin() es un método interno y no
                # se garantiza que exista en versiones futuras de la biblioteca.
                resp = http.client.HTTPResponse(sock, method='POST')
                resp.begin()
                htmlbody = _webclient.read_text(resp)
            finally:
                sock.close()

            if resp.status != 200:
                logging.error('Endpoint %s@%s failed to post configuration - %s' %
                    (self._vendorname, self._ip, resp.status))
                return False
            if not 'Provisioning complete' in htmlbody:
                logging.error('Endpoint %s@%s failed to set configuration server - not provisioned' %
                    (self._vendorname, self._ip))
                return False            
        except (socket.error, http.client.HTTPException) as e:
            logging.error('Endpoint %s@%s failed to connect - %s' %
                (self._vendorname, self._ip, str(e)))
            return False
        return True
