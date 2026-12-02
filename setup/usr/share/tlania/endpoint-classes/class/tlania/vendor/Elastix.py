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
from tlania.BaseEndpoint import BaseEndpoint
import tlania.vendor.Grandstream
from tlania.vendor import _webclient
from tlania.vendor._webclient import urlencode
import http.cookiejar
import re
import socket
import time
import os

class Endpoint(tlania.vendor.Grandstream.Endpoint):
    def __init__(self, amipool, dbpool, sServerIP, sIP, mac):
        BaseEndpoint.__init__(self, 'Elastix', amipool, dbpool, sServerIP, sIP, mac)
        self._timeZone = 'auto'
        self._language = 'es'

    def probeModel(self):
        ''' Sondea el modelo específico del teléfono Elastix. Este método solo debe
            ejecutarse en modelos que no son Grandstream (LXP-180) '''
        sModel = None
        htmlbody = ''
        try:
            response = _webclient.urlopen('http://' + self._ip + '/')
            htmlbody = _webclient.read_text(response)
        except _webclient.HTTPError as e:
            if e.code == 401 and 'WWW-Authenticate' in e.headers:
                m = re.search(r'realm="Base station"', e.headers['WWW-Authenticate'])
                if m != None:
                    sModel = 'LXP180'
        except Exception as e:
            pass

        if  sModel == None and 'fcgi/do?id=1' in htmlbody:
            # Esta condición significa que tenemos un LXP150 o LXP250
            try:
                opener, body = self._getAuthOpener_LXP150('admin', 'admin')
                if not opener is None:
                    m = re.search(r"id=hcProductName type=hidden value='(.+?)'", body)
                    if m != None:
                        if m.group(1) == 'SP-R50':
                            sModel = 'LXP150'
                        if m.group(1) == 'SP-R53':
                            sModel = 'LXP250'
            except Exception as e:
                logging.error('Endpoint %s@%s LXPx50 failed to authenticate - %s' %
                (self._vendorname, self._ip, str(e)))
                

        if sModel != None: self._saveModel(sModel)

    def updateLocalConfig(self):
        if self._model in ('LXP180',):
            return self._updateLocalConfig_LXP180()
        elif self._model in ('LXP150', 'LXP250'):
            return self._updateLocalConfig_LXPx50()
        else:
            # Delegar en la configuración antigua (Grandstream)
            return super(Endpoint, self).updateLocalConfig()
    
    # TODO: consolidar con método parecido de RCA
    def _updateLocalConfig_LXP180(self):
        # La configuración de este teléfono es verbosa en la red. 
        
        # No porque requiera autenticación Digest...
        # ...sino porque no hay manera de enviar toda la 
        # configuración de una vez, como un archivo de configuración. Por lo tanto
        # el siguiente código necesita enviar cada parte de la configuración en una
        # petición separada:
        
        # Eliminar cada una de las configuraciones de cuenta existentes, una por una:
        postvars = [
            ('ConfPage', 'sipsetting'),
            ('D7', 1),  # número de cuenta, base 0
            ('D28', 0), # 0 para deshabilitar, 1 para habilitar
            ('T23', ''),
            ('T24', ''),
            ('T20', ''),
            ('T21', ''),
            ('T22', ''),
            ('T2', ''),
            ('T4', 5060),
            ('D57', 0),
            ('T3', ''),
            ('D8', 0),
            ('D1', 0),
            ('T5', ''),
            ('T6', 3478),
            ('T25', ''),
            ('D30', 0),
            ('T32', ''),
            ('T33', ''),
            ('D31', 0),
            ('T34', ''),
            ('T35', ''),
            ('D33', 0),
            ('D11', 9),
            ('D58', 18),
            ('D59', 8),
            ('D60', 0),
            ('D61', 2),
            ('D62', 99),
            ('D63', 98),
            ('D64', -1),
            ('T18', 5060),
            ('D22', 2),
            ('t_ExpirySeconds', 3600),
            ('D65', 0),
            ('D66', 0),
            ('D67', 0),
            ('D68', 0),
            ('D46', 0),
            ('D47', 20),
            ('D29', 0),
            ('t_SiteIp', ''),
        ]
        for idx in range(self._max_sip_accounts -1, -1, -1):
            self._updateList(postvars, {'D7': idx})
            if not self._doAuthPostIP160s('/cgi-bin/config.cgi', postvars):
                return False
        
        # Ahora, enviar de nuevo las nuevas configuraciones de cuenta, una por una:
        stdvars = self._prepareVarList()
        for idx in range(len(stdvars['sip'])):
            self._updateList(postvars, {
                'D7':   idx,
                'D28':  1,
                'T23':  stdvars['sip'][idx].description,
                'T24':  stdvars['sip'][idx].description,
                'T20':  stdvars['sip'][idx].account,
                'T21':  stdvars['sip'][idx].account,
                'T22':  stdvars['sip'][idx].secret,
                'T2':   stdvars['server_ip'],
                'T25':  '*97'
            })
            if not self._doAuthPostIP160s('/cgi-bin/config.cgi', postvars):
                return False

        # Enviar la configuración de red AL FINAL
        if self._dhcp:
            postvars = [
                ('netsetting', 'networkset'),
                ('RadioGroup1', 'r1'),
            ]
        else:
            postvars = [
                ('netsetting', 'networkset'),
                ('RadioGroup2', 'r2'),
                ('textfield2', stdvars['static_ip']),
                ('textfield3', stdvars['static_mask']),
                ('textfield4', stdvars['static_gateway']),
                ('textfield5', stdvars['static_dns1']),
                ('textfield6', '0.0.0.0'),
            ]
            if stdvars['static_dns2'] != None:
                self._updateList(postvars, { 'textfield6': stdvars['static_dns2'] })
        if not self._doAuthPostIP160s('/cgi-bin/config.cgi', postvars):
            return False
        
        self._unregister()
        self._setConfigured()
        return True

    # TODO: consolidar con mismo método de RCA
    def _updateList(self, postvars, updatevars):
        for i in range(len(postvars)):
            if postvars[i][0] in updatevars:
                postvars[i] = (postvars[i][0], updatevars[postvars[i][0]])
    
    # TODO: consolidar con mismo método de RCA
    def _doAuthPostIP160s(self, urlpath, postvars):
        '''Envía una petición POST al teléfono IP160s, de la forma especial que requiere.

        El firmware del IP160s tiene una implementación deficiente del procesamiento de
        peticiones POST. Al procesar una petición POST, el firmware espera que cada una de
        las variables del formulario aparezca en una posición específica de la cadena
        de codificación que envía el navegador, en lugar de apoyarse en la estructura
        clave/valor que implica el protocolo de codificación. Este firmware funciona
        con los navegadores web ordinarios porque, por pura casualidad, envían
        las variables en el orden del formulario. Sin embargo, si se usa urllib para codificar un
        diccionario ordinario de variables, no hay garantía de orden (en
        Python 2.4) y las variables se envían desordenadas. El firmware
        establece entonces las variables según la posición recibida, lo que resulta
        en una configuración dañada.

        Un OrderedDict sería ideal para esto, pero por ahora se construye manualmente
        un arreglo de tuplas de 2 elementos y se usa para codificar los datos del POST.
        '''
        postdata = []
        for tuple in postvars:
            postdata.append(_webclient.quote_plus(tuple[0]) + '=' + _webclient.quote_plus(str(tuple[1])))
        return self._doAuthPost(urlpath, '&'.join(postdata))

    def _getAuthOpener_LXP150(self, http_user, http_pass):
        ''' Crea un abridor (opener) autenticado para la serie LXPx50.

        La autenticación HTTP del LXPx50 vuelve a ser extraña. Primero debe enviarse una petición
        al teléfono con una Cookie con un SessionId establecido en un número aleatorio
        entre 0 y 99999. Enviar 0 funciona igual de bien. La primera petición debe
        ser un GET que pida al teléfono calcular un hash para un nombre de usuario y
        una contraseña específicos. El hash está incrustado dentro de un fragmento HTML de la respuesta.
        Después, el hash debe enviarse como una nueva Cookie en una petición POST que también
        incluya el número SessionId original y el UserName como cookies. Un
        inicio de sesión exitoso devuelve una respuesta con el estado del teléfono, incluido el
        modelo del teléfono. Además, la respuesta tras un inicio de sesión exitoso incluye
        un nuevo SessionId que debe reemplazarse en la cookie del abridor.
        '''
        cookiejar = http.cookiejar.CookieJar(http.cookiejar.DefaultCookiePolicy(rfc2965=True))
        sesscookie = http.cookiejar.Cookie(None, 'SessionId', '0', None, False,
            self._ip, False, False,
            '/', False, False, str((int)(time.time() + 3600)),
            False, 'SessionId', None, None)        
        cookiejar.set_cookie(sesscookie)
        opener = _webclient.cookie_opener(cookiejar)
        response = opener.open('http://' + self._ip + '/fcgi/do?' + urlencode({
            'action': 'Encrypt',
            'UserName' : http_user,
            'Password' : http_pass}))
        body = _webclient.read_text(response)
        m = re.search(r"id=hcSingleResult type=hidden value='(.+?)'", body)
        if m is None:
            return (None, None)
        encrypted_password = m.group(1)
        
        sesscookie = http.cookiejar.Cookie(None, 'UserName', http_user, None, False,
            self._ip, False, False, '/', False, False, str((int)(time.time() + 3600)),
            False, 'UserName', None, None)
        cookiejar.set_cookie(sesscookie)
        sesscookie = http.cookiejar.Cookie(None, 'Password', encrypted_password, None, False,
            self._ip, False, False, '/', False, False, str((int)(time.time() + 3600)),
            False, 'Password', None, None)
        cookiejar.set_cookie(sesscookie)
        response = opener.open('http://' + self._ip + '/fcgi/do?id=1', 
            'SubmitData=begin%26Operation%3DCreateSession%26DestURL%3Did%6021%26SubmitData%3Dend')
        
        # Buscar el nuevo valor de SessionId. ¿Cómo, no hay cabecera Set-Cookie?
        body = _webclient.read_text(response)
        m = re.search(r"id=hcSessionIdNow type=hidden value='(.+?)'", body)
        if m != None:
            sesscookie = http.cookiejar.Cookie(None, 'SessionId', m.group(1), None, False,
                self._ip, False, False,
                '/', False, False, str((int)(time.time() + 3600)),
                False, 'SessionId', None, None)        
            cookiejar.set_cookie(sesscookie)
        else:
            logging.error('Endpoint %s@%s LXPx50 failed to authenticate - new session ID not found in response' %
                (self._vendorname, self._ip))
            return (None, None)
        
        # Las peticiones posteriores NO deben llevar las cookies UserName/Password
        cookiejar.clear(self._ip, '/', 'UserName')
        cookiejar.clear(self._ip, '/', 'Password')
        return (opener, body)
    
    def _updateLocalConfig_LXPx50(self):
        # Es necesario calcular la versión en minúsculas de la dirección MAC sin dos puntos
        sConfigFile = (self._mac.replace(':', '').lower()) + '.cfg'
        sConfigPath = self._tftpdir + '/' + sConfigFile
        
        vars = self._prepareVarList()
        
        # se usa _writeTemplate en lugar de _fetchTemplate porque el archivo
        # lo solicita TFTP al reiniciar
        self._writeTemplate('Elastix_LXPx50_cfg.tpl', vars, sConfigPath)
        
        # Preparar un opener con las cookies de autenticación
        try:
            opener, body = self._getAuthOpener_LXP150(self._http_username, self._http_password)
            if opener is None:
                # Falló la autenticación
                os.remove(sConfigPath)
                return False
        except Exception as e:
            logging.error('Endpoint %s@%s LXPx50 failed to authenticate - %s' %
                (self._vendorname, self._ip, str(e)))
            os.remove(sConfigPath)
            return False

        # Enviar el archivo de configuración a través de él
        try:
            with open(sConfigPath, 'rb') as f:
                cfgcontent = f.read()

            boundary = '------------------ENDPOINTCONFIG'
            postdata = _webclient.multipart_body(boundary, [
                (['Content-Disposition: form-data; name="uploadType"'],
                 '&Operation=Upload&DestUpFile=endpointconfig.cfg&'),
                (['Content-Disposition: form-data; name="importConfigFile"; filename="endpointconfig.cfg"',
                  'Content-Type: application/octet-stream'],
                 cfgcontent),
            ])

            request = _webclient.Request(
                'http://' + self._ip + '/fcgi/do?id=6&id=2',
                postdata,
                {'Content-Type': ' multipart/form-data; boundary=' + boundary})

            # Se sabe que la restauración de la configuración del teléfono se cuelga durante 25-30 segundos
            response = opener.open(request, timeout=40)

            body = _webclient.read_text(response)
            if not 'reboot' in body.lower():
                logging.error('Endpoint %s@%s failed to maintain authentication (POST)' %
                        (self._vendorname, self._ip))
                os.remove(sConfigPath)
                return False
        except socket.error as e:
            logging.error('Endpoint %s@%s failed to connect - %s' %
                    (self._vendorname, self._ip, str(e)))
            return False
        except _webclient.HTTPError as e:
            logging.error('Endpoint %s@%s unable to send file - %s' %
                (self._vendorname, self._ip, str(e)))
            return False
        
        # Reiniciar el teléfono.
        self._amireboot('aastra-check-cfg')
        self._unregister()
        self._setConfigured()
        return True
        
