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
import http.client
from tlania.BaseEndpoint import BaseEndpoint
import tlania.vendor.Atcom
from tlania.vendor import _webclient

class Endpoint(tlania.vendor.Atcom.Endpoint):
    def __init__(self, amipool, dbpool, sServerIP, sIP, mac):
        BaseEndpoint.__init__(self, 'Fanvil', amipool, dbpool, sServerIP, sIP, mac)
        self._bridge = True
        stdtimeZone = BaseEndpoint.getTimezoneOffset() // 60 // 60
        self._timeZone = stdtimeZone * 4

    def probeModel(self):
        '''Sondea el modelo específico del teléfono Fanvil

        Intenta obtener /title.htm . Contiene el modelo del teléfono
        '''
        self._http_username = 'admin'
        self._http_password = 'admin'
        htmlres = self._fetchAtcomAuthenticatedPage(('/information.htm', '/title.htm', '/currentstat.htm',))
        if htmlres != None:
            resource, htmlbody = htmlres

            # Fanvil devuelve /title.htm en el caso normal
            if resource == '/title.htm':
                # C56/C56P</span>
                m = re.search(r'((C|X|D|i)\d+S?)(/\w+)?</span>', htmlbody)
                if m != None:
                    self._saveModel(m.group(1))
                    return
            elif resource == '/information.htm':
                # H2S H3 H5
                m = re.search(r'((C|X|D|i|H)\d+S?)(/\w+)?</td>', htmlbody)
                if m != None:
                    self._saveModel(m.group(1))
                    return
            # El VopTech VI2007/VI2008 se identifica erróneamente como Fanvil
            elif resource == '/currentstat.htm':
                if 'VOIP PHONE' in htmlbody:
                    self._saveVendor('VOPTech')

                    # TODO: esta detección está duplicada en VOPTech.py
                    sipline3 = ('SIP LINE 3' in htmlbody)
                    iax = ('IAX' in htmlbody)
                    if iax and sipline3:
                        self._saveModel('VI2008')
                    elif iax and not sipline3:
                        self._saveModel('VI2007')
                    else:
                        self._saveModel('VI2006')

    def isModelV2(self):
        return (self._model in ('X1', 'X3', 'X3P', 'X4', 'X4P', 'X5', 'X5P', 'X6', 'X6P', 'C400', 'C400P', 'C600', 'C600P', 'D900','i20S', 'H5'))

    def updateLocalConfig(self):
        '''Configuración de los endpoints Fanvil

        Este teléfono es esencialmente un Atcom AT530+ con otra marca y directivas de
        configuración ligeramente distintas. Aparte de la plantilla, la
        interacción a nivel de red es idéntica a la del AT530.
        '''
        # Verificar que haya al menos una cuenta para configurar
        if len(self._accounts) <= 0:
            logging.error('Endpoint %s@%s has no accounts to configure' %
                (self._vendorname, self._ip))
            return False

        if self.isModelV2():
            if (self._model == 'X6') or (self._model == 'X1'):
                configVersion = self._fetchOldConfigVersion(('/default_user_config.txt',))
            else:
                configVersion = self._fetchOldConfigVersion(('/config.txt',))
        else:
            configVersion = self._fetchOldConfigVersion()
        if configVersion == None: return False
        t = str(int(''.join(configVersion.split('.'))) + 1)
        configVersion = t[:1] + '.' + t[1:]
        logging.info('Endpoint %s@%s new config version is %s' %
            (self._vendorname, self._ip, configVersion))

        # Es necesario calcular la versión en minúsculas de la dirección MAC sin dos puntos
        sConfigFile = (self._mac.replace(':', '').lower()) + '.cfg'
        # El fondo de pantalla solo se anuncia si el administrador copió la imagen al directorio TFTP
        # (el paquete no la incluye: UL-058 E-4)
        background = 'backgrounds/fanvil/%s/BACKGROUND.bmp' % (self._model,)
        if not (self._model and os.path.isfile(self._tftpdir + '/' + background)): background = None
        self._writeAtcom530Template(configVersion, sConfigFile, 'Fanvil_local.tpl',
            {'background': background})

        # Forzar la descarga de la nueva configuración seguida de un reinicio
        if self._transferConfig2Phone(sConfigFile):
            self._unregister()
            self._setConfigured()
            return True
        else:
            return False

    def _transferConfig2Phone(self, sConfigFile):
        if not self.isModelV2():
            return tlania.vendor.Atcom.Endpoint._transferConfig2Phone(self, sConfigFile)

        status = True

        with open(self._tftpdir + '/' + sConfigFile, 'rb') as f:
            content = f.read()

        conn, nonce = self._setupAtcomAuthentication()
        if conn == None: return False

        boundary = '------------------ENDPOINTCONFIG'
        postdata = _webclient.multipart_body(boundary, [
            (['Content-Disposition: form-data; name="CONFIG"; filename="/config.txt"',
              'Content-Type: text/plain'],
             content),
        ])
        conn.request('POST', '/config.htm', postdata,
            {
                'Content-Type' : ' multipart/form-data; boundary=' + boundary,
                'Connection' : 'keep-alive',
                'Cookie' : 'auth=' + nonce
            })
        try:
            resp = conn.getresponse()
            htmlbody = _webclient.read_text(resp)
            if resp.status != 200:
                logging.error('Endpoint %s@%s failed to post configuration - got response code %s' %
                    (self._vendorname, self._ip, resp.status))
                status = False
            elif (not 'Submit Success' in htmlbody):
                if not ('Phone in rebooting' in htmlbody):
                    logging.error('Endpoint %s@%s failed to post configuration - unknown body follows: %s' %
                        (self._vendorname, self._ip, htmlbody))
                    status = False

            # TODO: ¿esto compite con el reinicio del teléfono?
            if not self._cleanupAtcomAuthentication(conn, nonce):
                status = False
            return status
        except (socket.error, http.client.HTTPException):
             if self._model == 'X6':
                 status = True
                 return status
             else:    
                 logging.warning('Endpoint %s@%s HTTP Response Time Out' % (self._vendorname, self._ip))
                 return False
