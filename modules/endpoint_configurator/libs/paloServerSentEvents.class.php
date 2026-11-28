<?php
/*
 * Tlania PBX
 * Open Source IP Telephony and Unified Communications
 * https://github.com/tlaniapbx
 * Based on Issabel 5
 *
 * Modifications Copyright (C) 2026 Evert Daniel Romero Garrido <tlaniapbx@gmail.com>
 * Modified for Tlania: first modification 2026-11-16, last modification 2026-11-19.
 *
 * SPDX-FileCopyrightText: Copyright (c) 2023 Issabel Foundation
 * SPDX-FileCopyrightText: Copyright (c) 2006 Palosanto Solutions S. A.
 * SPDX-FileCopyrightText: 2026 Evert Daniel Romero Garrido <tlaniapbx@gmail.com>
 * SPDX-License-Identifier: GPL-2.0-only
 */
/*
  vim: set expandtab tabstop=4 softtabstop=4 shiftwidth=4:
  Codificación: UTF-8
  +----------------------------------------------------------------------+
  | Issabel version 5.0                                                  |
  | http://www.issabel.org                                               |
  +----------------------------------------------------------------------+
  | Copyright (c) 2023 Issabel Foundation                                |
  | Copyright (c) 2006 Palosanto Solutions S. A.                         |
  +----------------------------------------------------------------------+
  | The contents of this file are subject to the General Public License  |
  | (GPL) Version 2 (the "License"); you may not use this file except in |
  | compliance with the License. You may obtain a copy of the License at |
  | http://www.opensource.org/licenses/gpl-license.php                   |
  |                                                                      |
  | Software distributed under the License is distributed on an "AS IS"  |
  | basis, WITHOUT WARRANTY OF ANY KIND, either express or implied. See  |
  | the License for the specific language governing rights and           |
  | limitations under the License.                                       |
  +----------------------------------------------------------------------+
  | Autores: Alex Villacís Lasso <a_villacis@palosanto.com>              |
  +----------------------------------------------------------------------+
  $Id: paloServerSentEvents.class.php, Sun 08 Oct 2023 06:04:03 PM EDT, nicolas@issabel.com
*/
require_once 'libs/misc.lib.php';
require_once 'libs/paloSantoJSON.class.php';

class paloServerSentEvents
{
    private $_implementation;
    private $_module_name;

    function __construct($module_name, $implClass)
    {
        $this->_module_name = $module_name;
        if (is_object($implClass)) {
            $this->_implementation = $implClass;
        } else {
            $this->_implementation = new $implClass;
        }
    }

    function handle()
    {
        $jsonResponse = array();

        ignore_user_abort(true);
        set_time_limit(0);

        /* El estado del cliente (archivo de registro, socket de escaneo, lista de endpoints) vive solo
         * en la sesión, donde lo almacenó el módulo. La petición lleva
         * solo el hash de ese estado; un estado enviado por el cliente nunca se
         * usa, por lo que ninguna ruta ni socket puede venir del navegador. */
        $estadoHash = getParameter('clientstatehash');
        $sesion = (isset($_SESSION[$this->_module_name]) && is_array($_SESSION[$this->_module_name]))
            ? $_SESSION[$this->_module_name] : array();
        $estadoCliente = (isset($sesion['estadoCliente']) && is_array($sesion['estadoCliente']))
            ? $sesion['estadoCliente'] : NULL;
        $hashSesion = (isset($sesion['estadoClienteHash']) && is_string($sesion['estadoClienteHash']))
            ? $sesion['estadoClienteHash'] : NULL;

        // Modo a funcionar: Long-Polling, o Server-sent Events
        $sModoEventos = getParameter('serverevents');
        $bSSE = (!is_null($sModoEventos) && $sModoEventos);
        if ($bSSE) {
            Header('Content-Type: text/event-stream');
            $this->_printflush("retry: 1\n");
        } else {
            Header('Content-Type: application/json');
        }

        // Verificar hash correcto
        if (!is_string($estadoHash) || is_null($estadoCliente) || is_null($hashSesion)
            || !hash_equals($hashSesion, $estadoHash)) {
            $jsonResponse['estadoClienteHash'] = 'mismatch';
            if (is_string($estadoHash) && preg_match('/^[0-9a-f]{32}$/D', $estadoHash))
                $jsonResponse['hashRecibido'] = $estadoHash;
            $this->_jsonflush($bSSE, $jsonResponse);
            return;
        }

        $jsonResponse = $this->_implementation->createEmptyResponse();
        $bKeepListening = $this->_implementation->findInitialStateDifferences($estadoCliente, $jsonResponse);
        if (!$bKeepListening) {
            $jsonResponse['estadoClienteHash'] = self::generarEstadoHash($this->_module_name, $estadoCliente);
            $this->_jsonflush($bSSE, $jsonResponse);
        } else {
            $this->_implementation->setupBeforeEventLoop();
            $iTimeoutPoll = $this->_suggestEventTimeout();
            do {
                $this->_implementation->setupBeforeEventWait();

                // Se inicia espera larga con el navegador...
                $iTimestampInicio = time();
                while (connection_status() == CONNECTION_NORMAL
                    && $this->_implementation->isEmptyResponse($jsonResponse)
                    && time() - $iTimestampInicio <  $iTimeoutPoll) {

                    // La sesión permanece desbloqueada durante la espera: otras peticiones
                    // del mismo usuario no se bloquean hasta por dos minutos
                    $this->_sessionRelease();
                    $bWaited = $this->_implementation->waitForEvents();
                    $this->_sessionReopen();
                    if (!$bWaited) {
                        $jsonResponse['error'] = $this->_implementation->getErrMsg();
                        $this->_jsonflush($bSSE, $jsonResponse);
                        $this->_implementation->shutdown();
                        return;
                    }

                    if (isset($_SESSION[$this->_module_name]['estadoCliente'])
                        && $this->_implementation->checkInvalidatedWait($estadoCliente, $_SESSION[$this->_module_name]['estadoCliente'])) {
                        $jsonResponse['estadoClienteHash'] = 'invalidated';
                        $this->_jsonflush($bSSE, $jsonResponse);
                        $this->_implementation->shutdown();
                        return;
                    }

                    $bKeepListening = $this->_implementation->findEventStateDifferences($estadoCliente, $jsonResponse);
                }

                $jsonResponse['estadoClienteHash'] = self::generarEstadoHash($this->_module_name, $estadoCliente);
                $this->_jsonflush($bSSE, $jsonResponse);

                $jsonResponse = $this->_implementation->createEmptyResponse();
            } while ($bSSE && $bKeepListening && connection_status() == CONNECTION_NORMAL);
        }

        $this->_implementation->shutdown();
    }

    /* Desbloquear la sesión (sus datos permanecen en  entretanto). */
    private function _sessionRelease()
    {
        if (session_status() === PHP_SESSION_ACTIVE) session_write_close();
    }

    /* Bloquear y recargar la sesión de nuevo. El flujo ya envió sus
     * cabeceras: ahora no se pueden enviar cookies ni cabeceras de caché. */
    private function _sessionReopen()
    {
        if (session_status() !== PHP_SESSION_NONE || session_id() === '') return;
        ini_set('session.use_cookies', '0');
        session_cache_limiter('');
        @session_start();
    }

    private function _suggestEventTimeout()
    {
        $iTimeoutPoll = 2 * 60;
/*
        // Problemas con MSIE al haber más de un AJAX con respuesta larga
        if (strpos($_SERVER['HTTP_USER_AGENT'], 'MSIE ') !== false) {
            $iTimeoutPoll = 2;
        }
*/
        return $iTimeoutPoll;
    }

    private function _jsonflush($bSSE, $jsonResponse)
    {
        $json = new Services_JSON();
        $r = $json->encode($jsonResponse);
        if ($bSSE)
            $this->_printflush("data: $r\n\n");
        else $this->_printflush($r);
    }

    private function _printflush($s)
    {
        print $s;
        if (ob_get_level() > 0) ob_flush();
        flush();
    }

    static function generarEstadoHash($module_name, $estadoCliente)
    {
        $estadoHash = md5(serialize($estadoCliente));
        $_SESSION[$module_name]['estadoCliente'] = $estadoCliente;
        $_SESSION[$module_name]['estadoClienteHash'] = $estadoHash;

        return $estadoHash;
    }

}
?>
