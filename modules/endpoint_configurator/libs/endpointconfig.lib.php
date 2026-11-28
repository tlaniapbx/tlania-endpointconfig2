<?php
/*
 * Tlania PBX
 * Open Source IP Telephony and Unified Communications
 * https://github.com/tlaniapbx
 * Based on Issabel 5
 *
 * Modifications Copyright (C) 2026 Evert Daniel Romero Garrido <tlaniapbx@gmail.com>
 * Modified for Tlania: first modification 2026-11-16, last modification 2026-11-21.
 *
 * SPDX-FileCopyrightText: 2026 Evert Daniel Romero Garrido <tlaniapbx@gmail.com>
 * SPDX-License-Identifier: GPL-2.0-only
 */
/* vim: set expandtab tabstop=4 softtabstop=4 shiftwidth=4:
  Codificación: UTF-8
  +----------------------------------------------------------------------+
  | Issabel version 5.0                                                  |
  | http://www.issabel.org                                               |
  +----------------------------------------------------------------------+
  | The contents of this file are subject to the General Public License  |
  | (GPL) Version 2 (the "License"); you may not use this file except in |
  | compliance with the License. You may obtain a copy of the License at |
  | http://www.opensource.org/licenses/gpl-license.php                   |
  +----------------------------------------------------------------------+
*/

/*
 * Funciones auxiliares compartidas por el módulo endpoint_configurator: token CSRF, validación anclada
 * de MAC/IPv4, las ubicaciones privadas del registro de progreso de la configuración
 * y del socket de escaneo de red, y la recopilación de las cuentas
 * registradas en Asterisk (contactos PJSIP y peers IAX2) mediante AMI.
 */

if (!defined('ENDPOINTCONFIG_CSRF_KEY')) define('ENDPOINTCONFIG_CSRF_KEY', 'endpointconfig_csrf');
if (!defined('ENDPOINTCONFIG_AGI_MANAGER')) define('ENDPOINTCONFIG_AGI_MANAGER', '/var/lib/asterisk/agi-bin/phpagi-asmanager.php');

/* ------------------------------------------------------------------ CSRF */

/* Token por sesión que toda petición que cambia el estado debe devolver. */
function endpointconfigCsrfToken()
{
    if (!isset($_SESSION[ENDPOINTCONFIG_CSRF_KEY]) || !is_string($_SESSION[ENDPOINTCONFIG_CSRF_KEY])
        || strlen($_SESSION[ENDPOINTCONFIG_CSRF_KEY]) < 32) {
        $_SESSION[ENDPOINTCONFIG_CSRF_KEY] = bin2hex(random_bytes(32));
    }
    return $_SESSION[ENDPOINTCONFIG_CSRF_KEY];
}

function endpointconfigCsrfValid($token)
{
    return is_string($token) && $token !== ''
        && isset($_SESSION[ENDPOINTCONFIG_CSRF_KEY]) && is_string($_SESSION[ENDPOINTCONFIG_CSRF_KEY])
        && $_SESSION[ENDPOINTCONFIG_CSRF_KEY] !== ''
        && hash_equals($_SESSION[ENDPOINTCONFIG_CSRF_KEY], $token);
}

/* Token enviado por la petición: cabecera X-CSRF-Token o campo POST (nunca la
 * query string, que llega a los logs y a las cabeceras Referer). */
function endpointconfigCsrfFromRequest()
{
    if (isset($_SERVER['HTTP_X_CSRF_TOKEN']) && is_string($_SERVER['HTTP_X_CSRF_TOKEN']))
        return $_SERVER['HTTP_X_CSRF_TOKEN'];
    if (isset($_POST[ENDPOINTCONFIG_CSRF_KEY]) && is_string($_POST[ENDPOINTCONFIG_CSRF_KEY]))
        return $_POST[ENDPOINTCONFIG_CSRF_KEY];
    return NULL;
}

/* Token de los flujos de eventos. EventSource solo puede enviarlo en la URL, por lo que
 * se deriva del token de sesión (HMAC: no puede convertirse de vuelta en el
 * token de escritura) y solo abre los flujos de progreso de solo lectura. */
function endpointconfigStreamToken()
{
    return hash_hmac('sha256', 'endpointconfig-event-stream', endpointconfigCsrfToken());
}

/* Acciones que solo leen datos: permitidas con GET y sin token. */
function endpointconfigReadOnlyActions()
{
    return array('loadModels', 'loadStatus', 'loadEndpoints', 'loadUnassignedAccounts',
        'getConfigLog', 'download');
}

/* Flujos de eventos: token requerido (se permite query string), cualquier método. */
function endpointconfigStreamActions()
{
    return array('scanStatus', 'configStatus');
}

/*
 * Verifica la petición para . NULL significa la página principal del reporte. Las acciones
 * de solo lectura (y el loadDetails de cada diálogo) pasan; toda otra acción debe
 * ser un POST que lleve el token de sesión. Devuelve NULL cuando se permite, o el
 * mensaje de error.
 */
function endpointconfigCsrfGuard($action, $method = NULL)
{
    if (is_null($method))
        $method = isset($_SERVER['REQUEST_METHOD']) ? $_SERVER['REQUEST_METHOD'] : 'GET';
    if (is_null($action)) return NULL;
    if (!is_string($action)) return _tr('Invalid or missing security token. Reload the page and try again.');

    if (in_array($action, endpointconfigReadOnlyActions(), TRUE)
        || preg_match('/^\w+_loadDetails$/D', $action)) return NULL;

    if (in_array($action, endpointconfigStreamActions(), TRUE)) {
        $s = isset($_GET['endpointconfig_stream']) ? $_GET['endpointconfig_stream'] : NULL;
        $ok = endpointconfigCsrfValid(endpointconfigCsrfFromRequest())
            || (is_string($s) && isset($_SESSION[ENDPOINTCONFIG_CSRF_KEY]) && is_string($_SESSION[ENDPOINTCONFIG_CSRF_KEY])
                && strlen($_SESSION[ENDPOINTCONFIG_CSRF_KEY]) >= 32 && hash_equals(endpointconfigStreamToken(), $s));
        return $ok ? NULL : _tr('Invalid or missing security token. Reload the page and try again.');
    }

    if (strtoupper((string)$method) !== 'POST')
        return _tr('This action requires a POST request');
    if (!endpointconfigCsrfValid(endpointconfigCsrfFromRequest()))
        return _tr('Invalid or missing security token. Reload the page and try again.');
    return NULL;
}

/* Campo oculto del formulario que lleva el token. */
function endpointconfigCsrfInput()
{
    return "<input type='hidden' name='".ENDPOINTCONFIG_CSRF_KEY."' value='".
        htmlspecialchars(endpointconfigCsrfToken(), ENT_QUOTES, 'UTF-8')."' />";
}

/* ------------------------------------------------------------ validation */

/* Dirección MAC tal como la almacena el módulo: seis pares hexadecimales separados por dos puntos. */
function endpointconfigValidMac($s)
{
    return is_string($s) && preg_match('/^([[:xdigit:]]{2}:){5}[[:xdigit:]]{2}$/D', $s) === 1;
}

/* Dirección IPv4 con puntos, cada octeto 0-255, nada más. */
function endpointconfigValidIPv4($s)
{
    if (!is_string($s) || preg_match('/^(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})$/D', $s, $regs) !== 1)
        return FALSE;
    for ($i = 1; $i <= 4; $i++) if ((int)$regs[$i] > 255) return FALSE;
    return TRUE;
}

/* Red a escanear: IPv4/prefijo, primer octeto distinto de 0, prefijo 0-32. */
function endpointconfigValidScanMask($s)
{
    if (!is_string($s) || preg_match('/^([0-9.]+)\/(\d{1,2})$/D', $s, $regs) !== 1) return FALSE;
    if (!endpointconfigValidIPv4($regs[1]) || (int)$regs[1] == 0) return FALSE;
    return ((int)$regs[2] <= 32);
}

/* ------------------------------------------------- estado del cliente de la sesión */

/* Valor de  en el estado del cliente del lado del servidor de , o NULL. */
function endpointconfigSessionState($module_name, $key)
{
    if (!isset($_SESSION[$module_name]) || !is_array($_SESSION[$module_name])) return NULL;
    if (!isset($_SESSION[$module_name]['estadoCliente']) || !is_array($_SESSION[$module_name]['estadoCliente']))
        return NULL;
    return isset($_SESSION[$module_name]['estadoCliente'][$key])
        ? $_SESSION[$module_name]['estadoCliente'][$key] : NULL;
}

/* Socket del escaneo de red aún en ejecución para esta sesión, o NULL. El
 * demonio de escaneo elimina su directorio privado cuando termina; una sesión cuyo
 * escaneo terminó sin que el navegador siguiera su progreso se limpia aquí, de modo que
 * no bloquee escaneos ni configuraciones posteriores hasta cerrar sesión. */
function endpointconfigActiveScanSocket($module_name)
{
    $sock = endpointconfigSessionState($module_name, 'scanSocket');
    if (is_null($sock)) return NULL;
    if (endpointconfigIsScanSocketPath($sock) && is_dir(dirname($sock))) return $sock;
    endpointconfigClearScanSocket($module_name);
    return NULL;
}

/* Registro de progreso de la configuración de endpoints aún en ejecución para esta sesión,
 * o NULL. Una configuración que terminó sin que el navegador siguiera su
 * progreso se finaliza aquí igual que lo hace el flujo de progreso:  recibe
 * el registro completo (almacenado como último registro), se elimina el archivo y se
 * limpia el estado, de modo que no bloquee escaneos ni configuraciones posteriores hasta cerrar sesión. */
function endpointconfigActiveConfigLog($module_name, $onFinished = NULL)
{
    $log = endpointconfigSessionState($module_name, 'configLog');
    if (is_null($log)) return NULL;
    if (endpointconfigIsConfigLogPath($log) && is_file($log)) {
        $s = (string)@file_get_contents($log);
        if (strpos($s, 'END ENDPOINT CONFIGURATION') === FALSE) return $log;
        if (is_callable($onFinished)) call_user_func($onFinished, $s);
        @unlink($log);
    }
    $_SESSION[$module_name]['estadoCliente']['configLog'] = NULL;
    $_SESSION[$module_name]['estadoCliente']['logOffset'] = 0;
    return NULL;
}

function endpointconfigClearScanSocket($module_name)
{
    if (isset($_SESSION[$module_name]['estadoCliente']) && is_array($_SESSION[$module_name]['estadoCliente']))
        $_SESSION[$module_name]['estadoCliente']['scanSocket'] = NULL;
}

/* ----------------------------------------- registro de progreso de la configuración */

/* Directorio privado (0700, propiedad del usuario del servidor web) para los registros de progreso. */
function endpointconfigPrivateDir()
{
    return rtrim(sys_get_temp_dir(), '/').'/tlania-endpointconfig';
}

function endpointconfigProcessUid()
{
    return function_exists('posix_geteuid') ? posix_geteuid() : NULL;
}

/* Crea o verifica el directorio privado; devuelve su ruta o NULL. */
function endpointconfigEnsurePrivateDir()
{
    $dir = endpointconfigPrivateDir();
    if (!file_exists($dir) && !is_link($dir)) {
        $old = umask(077);
        @mkdir($dir, 0700);
        umask($old);
    }
    clearstatcache(TRUE, $dir);
    if (is_link($dir) || !is_dir($dir)) return NULL;
    $uid = endpointconfigProcessUid();
    if (!is_null($uid) && fileowner($dir) !== $uid) return NULL;
    if ((fileperms($dir) & 0077) != 0 && !@chmod($dir, 0700)) return NULL;
    return $dir;
}

/* TRUE cuando  nombra un registro de progreso que crea este módulo (tempnam). */
function endpointconfigIsConfigLogPath($path)
{
    if (!is_string($path)) return FALSE;
    $dir = endpointconfigPrivateDir();
    if (preg_match('#^'.preg_quote($dir, '#').'/endpointconfig-[A-Za-z0-9]{6,32}$#D', $path) !== 1)
        return FALSE;
    return !is_link($path) && (!file_exists($path) || is_file($path));
}

/* Nuevo registro de progreso vacío en el directorio privado, o NULL. */
function endpointconfigNewConfigLog()
{
    $dir = endpointconfigEnsurePrivateDir();
    if (is_null($dir)) return NULL;
    $path = @tempnam($dir, 'endpointconfig-');
    if ($path === FALSE) return NULL;
    if (!endpointconfigIsConfigLogPath($path)) {
        // tempnam() recurrió a otro directorio: nunca usar ese archivo
        if (dirname($path) === $dir) @unlink($path);
        return NULL;
    }
    return $path;
}

/* ---------------------------------------------------- socket de control del escaneo */

/*
 * TRUE cuando  es un socket de control de detect_endpoints. detect_endpoints (ejecutado
 * como root mediante tlania-helper) imprime la ruta del socket en la primera línea de
 * su salida; el socket vive en un directorio privado de mkdtemp:
 * /run/detect_endpoints-XXXXXXXX/scan.sock (dir 0710 root:asterisk, socket
 * 0660). Cualquier otra ubicación, un symlink o un archivo que no sea socket se rechaza.
 */
function endpointconfigIsScanSocketPath($path)
{
    if (!is_string($path)) return FALSE;
    if (preg_match('#\A/run/detect_endpoints-[A-Za-z0-9_]{8}/scan\.sock\z#', $path) !== 1) return FALSE;
    if (is_link($path) || is_link(dirname($path))) return FALSE;
    return (!file_exists($path) || filetype($path) === 'socket');
}

/* ------------------------------------------------ cuentas registradas */

/* Grupo usado para los límites de cuentas por tecnología: pjsip comparte el límite de SIP. */
function endpointconfigTechBucket($tech)
{
    return ($tech == 'pjsip') ? 'sip' : $tech;
}

/* Parte de host (solo IPv4) de una URI SIP como sip:101@192.168.1.50:5060;ob */
function endpointconfigUriHost($uri)
{
    if (!is_string($uri)) return NULL;
    if (preg_match('/^<?sips?:(?:[^@;>]*@)?([0-9.]+)(?::\d+)?(?:[;>?].*)?$/Ds', $uri, $regs) !== 1)
        return NULL;
    return endpointconfigValidIPv4($regs[1]) ? $regs[1] : NULL;
}

/* Parte de host de un valor ViaAddr como 192.168.1.50:5060 */
function endpointconfigViaHost($via)
{
    if (!is_string($via) || preg_match('/^([0-9.]+)(?::\d+)?$/D', trim($via), $regs) !== 1) return NULL;
    return endpointconfigValidIPv4($regs[1]) ? $regs[1] : NULL;
}

/* Nombres de cuenta como los usan los dispositivos de tlaniaPBX (sin separadores ni espacios). */
function endpointconfigValidAccountName($s)
{
    return is_string($s) && preg_match('/^[A-Za-z0-9_.+*#-]{1,80}$/D', $s) === 1;
}

/*
 * Filas array(tech, account, ip) de los eventos ContactList de
 * PJSIPShowContacts. Los contactos inalcanzables o eliminados se omiten.
 */
function endpointconfigParsePJSIPContacts(array $events)
{
    $rows = array();
    foreach ($events as $ev) {
        if (!is_array($ev) || !isset($ev['Event']) || strcasecmp($ev['Event'], 'ContactList') != 0) continue;
        $status = isset($ev['Status']) ? $ev['Status'] : '';
        if (in_array($status, array('Unreachable', 'Unavailable', 'Removed'), TRUE)) continue;

        $account = (isset($ev['Endpoint']) && trim($ev['Endpoint']) !== '') ? trim($ev['Endpoint']) : NULL;
        if (is_null($account) && isset($ev['ObjectName'])) {
            $p = explode(';@', $ev['ObjectName'], 2);
            $account = trim($p[0]);
        }
        if (!endpointconfigValidAccountName($account)) continue;

        $ip = isset($ev['Uri']) ? endpointconfigUriHost($ev['Uri']) : NULL;
        if (is_null($ip) && isset($ev['ViaAddr'])) $ip = endpointconfigViaHost($ev['ViaAddr']);
        if (is_null($ip)) continue;

        $rows[] = array('tech' => 'pjsip', 'account' => $account, 'ip' => $ip);
    }
    return $rows;
}

/*
 * Alternativa: filas de los eventos EndpointList de PJSIPShowEndpoints, cuyo
 * campo Contacts lista pares "aor/uri," de los contactos registrados.
 */
function endpointconfigParsePJSIPEndpoints(array $events)
{
    $rows = array();
    foreach ($events as $ev) {
        if (!is_array($ev) || !isset($ev['Event']) || strcasecmp($ev['Event'], 'EndpointList') != 0) continue;
        $account = isset($ev['ObjectName']) ? trim($ev['ObjectName']) : NULL;
        if (!endpointconfigValidAccountName($account) || !isset($ev['Contacts'])) continue;
        foreach (explode(',', $ev['Contacts']) as $c) {
            $c = trim($c);
            if ($c === '') continue;
            $p = explode('/', $c, 2);
            if (count($p) < 2) continue;
            $ip = endpointconfigUriHost($p[1]);
            if (!is_null($ip)) $rows[] = array('tech' => 'pjsip', 'account' => $account, 'ip' => $ip);
        }
    }
    return $rows;
}

/* Filas del texto de "iax2 show peers" (peers con estado OK). */
function endpointconfigParseIAX2Peers($text)
{
    $rows = array();
    if (!is_string($text)) return $rows;
    foreach (explode("\n", $text) as $s) {
        // 2002   127.0.0.1  (D)  255.255.255.255  40001    OK (1 ms)
        $l = preg_split('/\s+/', trim($s));
        if (count($l) > 5 && endpointconfigValidIPv4($l[1]) && $l[5] == 'OK') {
            $p = explode('/', $l[0]);
            if (endpointconfigValidAccountName($p[0]))
                $rows[] = array('tech' => 'iax2', 'account' => $p[0], 'ip' => $l[1]);
        }
    }
    return $rows;
}

/*
 * Ejecuta una acción de lista AMI y devuelve sus eventos de elementos, o NULL cuando
 * la acción es rechazada. Los eventos se leen hasta el evento de finalización.
 */
function endpointconfigAmiList($astman, $action, $itemEvent, $completeEvent, $maxEvents = 20000)
{
    $actionid = 'endpointconfig-'.bin2hex(random_bytes(6));
    $r = $astman->send_request($action, array('ActionID' => $actionid));
    if (!is_array($r) || !isset($r['Response']) || $r['Response'] != 'Success') return NULL;

    $events = array();
    $empty = 0;
    for ($i = 0; $i < $maxEvents; $i++) {
        $ev = $astman->wait_response(TRUE, TRUE);
        if (!is_array($ev) || count($ev) <= 0) {
            if (++$empty >= 3) break;   // tiempo de espera agotado o conexión cerrada
            continue;
        }
        if (!isset($ev['Event'])) continue;
        if (isset($ev['ActionID']) && $ev['ActionID'] !== $actionid) continue;
        if (strcasecmp($ev['Event'], $completeEvent) == 0) break;
        if (strcasecmp($ev['Event'], $itemEvent) == 0) $events[] = $ev;
    }
    return $events;
}

/*
 * Cuentas registradas en Asterisk como filas array(tech, account, ip): contactos
 * PJSIP (PJSIPShowContacts, con alternativa a PJSIPShowEndpoints) y peers
 * IAX2. No se usa chan_sip (Asterisk 21+ no tiene chan_sip).
 */
function endpointconfigCollectRegistered($astman)
{
    $rows = array();
    $events = endpointconfigAmiList($astman, 'PJSIPShowContacts', 'ContactList', 'ContactListComplete');
    if (is_array($events)) {
        $rows = array_merge($rows, endpointconfigParsePJSIPContacts($events));
    } else {
        $events = endpointconfigAmiList($astman, 'PJSIPShowEndpoints', 'EndpointList', 'EndpointListComplete');
        if (is_array($events)) $rows = array_merge($rows, endpointconfigParsePJSIPEndpoints($events));
    }

    $r = $astman->Command('iax2 show peers');
    if (is_array($r) && isset($r['data']) && (!isset($r['Response']) || $r['Response'] != 'Error'))
        $rows = array_merge($rows, endpointconfigParseIAX2Peers($r['data']));
    return $rows;
}

/* array(ip => array(tech => lista de cuentas)) */
function endpointconfigRegisteredByIP(array $rows)
{
    $r = array();
    foreach ($rows as $row) {
        if (!isset($r[$row['ip']]))
            $r[$row['ip']] = array('sip' => array(), 'iax2' => array(), 'pjsip' => array());
        if (!in_array($row['account'], $r[$row['ip']][$row['tech']], TRUE))
            $r[$row['ip']][$row['tech']][] = $row['account'];
    }
    return $r;
}

/* array(tech => array(account => ip)) */
function endpointconfigRegisteredByAccount(array $rows)
{
    $r = array('sip' => array(), 'iax2' => array(), 'pjsip' => array());
    foreach ($rows as $row) $r[$row['tech']][$row['account']] = $row['ip'];
    return $r;
}

/* Conexión AMI autenticada al Asterisk local (eventos desactivados), o NULL. */
function endpointconfigAmiConnect()
{
    if (!class_exists('AGI_AsteriskManager') && is_file(ENDPOINTCONFIG_AGI_MANAGER))
        require_once ENDPOINTCONFIG_AGI_MANAGER;
    if (!class_exists('AGI_AsteriskManager') || !function_exists('obtenerClaveAMIAdmin')) return NULL;
    $astman = new AGI_AsteriskManager();
    if (!$astman->connect('127.0.0.1', 'admin', obtenerClaveAMIAdmin(), 'off')) return NULL;
    return $astman;
}

/* Cuentas registradas en el Asterisk local, o NULL cuando AMI no está disponible. */
function endpointconfigRegisteredAccounts()
{
    $astman = endpointconfigAmiConnect();
    if (is_null($astman)) return NULL;
    $rows = endpointconfigCollectRegistered($astman);
    $astman->disconnect();
    return $rows;
}
?>
