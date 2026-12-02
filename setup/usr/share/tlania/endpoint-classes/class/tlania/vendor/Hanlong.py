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
import re
from tlania.vendor import _webclient

class Endpoint(tlania.vendor.Grandstream.Endpoint):
    def __init__(self, amipool, dbpool, sServerIP, sIP, mac):
        BaseEndpoint.__init__(self, 'Hanlong', amipool, dbpool, sServerIP, sIP, mac)
        self._timeZone = 'auto'
        self._language = 'es'

    def probeModel(self):
        '''Sondea el modelo específico del teléfono Hanlong

        Para sondear el modelo específico se intenta una sesión http. Tras la 
        autenticación, la página de estado revela el modelo del teléfono.
        '''
        sModel = None
        # Intentar detectar Hanlong con firmware actualizado
        try:
            opener = _webclient.auth_opener('http://' + self._ip + '/', 'admin', 'admin')
            response = opener.open('http://' + self._ip + '/')
            htmlbody = _webclient.read_text(response)
            #  <TR>
            #  <td width="220"><script> document.write(jscs.product_type);</script></td>
            #  <td width="250">UC862</td>
            #  <TR>
            m = re.search(r'product_type\);</script></TD>.*?<TD.*?>(\w+)', htmlbody, re.IGNORECASE | re.DOTALL)
            if m != None:
                sModel = m.group(1)
        except Exception as e:
            pass        
        
        if sModel != None: self._saveModel(sModel)
        
        
    def _enableStaticProvisioning(self, vars):
    
        vars.update({'Update' : 'SaveSet'})
        return self._doAuthPost('/save_management.htm_auto_provision.htm', vars)        
        
    def _updateVarsByModel(self, stdvars, vars):
        if self._model in ('UC862',):
            vars.update({
                # Dejar en blanco el phonesrv estándar de Grandstream porque el espacio del
                # firmware para él es demasiado corto para el hash completo. Usar P4401 en su lugar.
                'P331'  :   '',
                'P4401' :   stdvars['phonesrv'] + '/internal.xml',
                'P3316' :   'Tlania - Internal',
                'P4402' :   stdvars['phonesrv'] + '/external.xml',
                'P3312' :   'Tlania - External',
                
                # Permitir que DHCP reemplace el servidor de configuración (0/1)
                'P145'  :   '0',
            })

    def _grandstreamvarmap(self):                           
        # El valor P de accountname no se usa en Hanlong, pero debe existir
        # porque se referencia en la clase padre
        varmap = [
            {'enable'               :   'P271', # Habilitar cuenta
             'accountname'          :   'P270',
             'sipserver'            :   'P47',  # Servidor SIP
             'sipid'                :   'P35',  # ID de usuario SIP
             'authid'               :   'P36',  # ID de autenticación
             'secret'               :   'P34',  # Contraseña de autenticación
             'displayname'          :   'P3',   # Nombre visible (John Doe)
             'outboundproxy'        :   'P48',  # Proxy de salida
             'autoanswercallinfo'   :   'P298', # Habilitar respuesta automática por Call-Info
            },
            {'enable'               :   'P401', # Habilitar cuenta
             'accountname'          :   'P270',
             'sipserver'            :   'P747', # Servidor SIP
             'sipid'                :   'P735', # ID de usuario SIP
             'authid'               :   'P736', # ID de autenticación
             'secret'               :   'P734', # Contraseña de autenticación
             'displayname'          :   'P703', # Nombre visible (John Doe)
             'outboundproxy'        :   'P748', # Proxy de salida
             'autoanswercallinfo'   :   'P438', # Habilitar respuesta automática por Call-Info
            },
            {'enable'               :   'P501', # Habilitar cuenta
             'accountname'          :   'P270',
             'sipserver'            :   'P502', # Servidor SIP
             'sipid'                :   'P504', # ID de usuario SIP
             'authid'               :   'P505', # ID de autenticación
             'secret'               :   'P506', # Contraseña de autenticación
             'displayname'          :   'P507', # Nombre visible (John Doe)
             'outboundproxy'        :   'P503',  # Proxy de salida
             'autoanswercallinfo'   :   'P538', # Habilitar respuesta automática por Call-Info
            },
            {'enable'               :   'P601', # Habilitar cuenta
             'accountname'          :   'P270',
             'sipserver'            :   'P602', # Servidor SIP
             'sipid'                :   'P604', # ID de usuario SIP
             'authid'               :   'P605', # ID de autenticación
             'secret'               :   'P606', # Contraseña de autenticación
             'displayname'          :   'P607', # Nombre visible (John Doe)
             'outboundproxy'        :   'P603', # Proxy de salida
             'autoanswercallinfo'   :   'P638', # Habilitar respuesta automática por Call-Info
            },
            {'enable'               :   'P1701',# Habilitar cuenta
             'accountname'          :   'P270',
             'sipserver'            :   'P1702',# Servidor SIP
             'sipid'                :   'P1704',# ID de usuario SIP
             'authid'               :   'P1705',# ID de autenticación
             'secret'               :   'P1706',# Contraseña de autenticación
             'displayname'          :   'P1707',# Nombre visible (John Doe)
             'outboundproxy'        :   'P1703',# Proxy de salida
             'autoanswercallinfo'   :   'P1738',# Habilitar respuesta automática por Call-Info
            },
            {'enable'               :   'P1801',# Habilitar cuenta
             'accountname'          :   'P270',
             'sipserver'            :   'P1802',# Servidor SIP
             'sipid'                :   'P1804',# ID de usuario SIP
             'authid'               :   'P1805',# ID de autenticación
             'secret'               :   'P1806',# Contraseña de autenticación
             'displayname'          :   'P1807',# Nombre visible (John Doe)
             'outboundproxy'        :   'P1803',# Proxy de salida
             'autoanswercallinfo'   :   'P1838',# Habilitar respuesta automática por Call-Info
            },
        ]
        return varmap   

    def _rebootbyhttp(self):
        return self._doAuthGet('/rb_phone.htm')
