<?php
/*
 * Tlania PBX
 * Open Source IP Telephony and Unified Communications
 * https://github.com/tlaniapbx
 * Based on Issabel 5
 *
 * Copyright (C) 2026 Evert Daniel Romero Garrido <tlaniapbx@gmail.com>
 *
 * This program is free software; you can redistribute it and/or modify
 * it under the terms of the GNU General Public License as published by
 * the Free Software Foundation; either version 2 of the License, or
 * (at your option) any later version.
 *
 * This program is distributed in the hope that it will be useful,
 * but WITHOUT ANY WARRANTY; without even the implied warranty of
 * MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
 * GNU General Public License for more details.
 *
 * SPDX-FileCopyrightText: 2026 Evert Daniel Romero Garrido <tlaniapbx@gmail.com>
 * SPDX-License-Identifier: GPL-2.0-or-later
 */
/*
 * Prueba de regresión de los flujos de eventos de endpoint_configurator (scanStatus,
 * configStatus) en PHP 8.5.
 *
 * Cubre:
 *  - paloServerSentEvents::handle() toma el estado del cliente (registro de progreso,
 *    socket de escaneo, lista de endpoints) solo de la sesión: un "clientstate" enviado
 *    por la petición nunca se usa, un hash ausente o incorrecto es una discrepancia.
 *  - paloEndpointConfigStatus abre y elimina solo un registro de progreso creado
 *    por el módulo en su directorio privado; ninguna otra ruta se lee
 *    ni se elimina.
 *  - paloEndpointScanStatus se conecta solo a un socket de detect_endpoints en
 *    /run/detect_endpoints-XXXXXXXX/scan.sock.
 *  - Sin advertencias, avisos ni deprecaciones de PHP (E_ALL).
 *
 * paloDB, las funciones auxiliares del framework y Services_JSON se reemplazan por pequeñas simulaciones
 * (Services_JSON proviene de la copia del framework junto a este repositorio
 * cuando está presente). No se necesita instalación de Tlania, Asterisk ni de base de datos.
 *
 * Uso: php tests/web_sse_test.php
 *        EPC_REPO=<otra copia> php tests/web_sse_test.php   (probar otro árbol)
 * Imprime una línea PASS/FAIL por aserción; termina con 1 cuando alguna aserción falla.
 * El test se vuelve a ejecutar con sys_temp_dir apuntando a un directorio temporal
 * nuevo bajo el directorio temporal del sistema, eliminado al salir.
 */

if (getenv('EPC_SSE_CHILD') === FALSE) {
    $scratch = rtrim(sys_get_temp_dir(), '/').'/epc-sse-'.bin2hex(random_bytes(6));
    mkdir($scratch, 0700);
    $cmd = escapeshellarg(PHP_BINARY).' -d sys_temp_dir='.escapeshellarg($scratch).' '.escapeshellarg(__FILE__);
    $ret = 1;
    passthru('EPC_SSE_CHILD=1 '.$cmd, $ret);
    exec('rm -rf '.escapeshellarg($scratch));
    exit($ret);
}

error_reporting(E_ALL);
$php_messages = array();
set_error_handler(function ($errno, $errstr, $errfile, $errline) {
    if (!(error_reporting() & $errno)) return true;
    // header() tras iniciada la salida de la prueba: artefacto de la CLI, no un defecto del módulo
    if (strpos($errstr, 'Cannot modify header information') === 0) return true;
    $GLOBALS['php_messages'][] = "$errstr at ".basename($errfile).":$errline";
    return true;
});

$repo = getenv('EPC_REPO') ? rtrim(getenv('EPC_REPO'), '/') : dirname(__DIR__);
$module = "$repo/modules/endpoint_configurator";
$framework = dirname(dirname(__DIR__)).'/tlania-framework/framework/html';
$scratch = rtrim(sys_get_temp_dir(), '/');

$failures = 0;
function check($name, $ok, $detail = '')
{
    global $failures;
    echo ($ok ? 'PASS' : 'FAIL').": $name".((!$ok && $detail !== '') ? "\n  $detail" : '')."\n";
    if (!$ok) $failures++;
}

function section($name, callable $fn)
{
    $GLOBALS['php_messages'] = array();
    try {
        $fn();
    } catch (Throwable $e) {
        check("$name: checks ran without errors", FALSE,
            get_class($e).': '.$e->getMessage().' at '.basename($e->getFile()).':'.$e->getLine());
    }
    check("$name: no PHP warnings, notices or deprecations", count($GLOBALS['php_messages']) == 0,
        implode("\n  ", $GLOBALS['php_messages']));
}

/* ----------------------------------------------------------------- simulaciones */

// Sustitutos del framework, encontrados mediante include_path como libs/*.php
$fakelibs = "$scratch/fakelibs";
@mkdir("$fakelibs/libs", 0700, TRUE);
file_put_contents("$fakelibs/libs/misc.lib.php", '<?php
if (!function_exists("_tr")) { function _tr($s) { return $s; } }
if (!function_exists("getParameter")) {
    function getParameter($p) {
        if (isset($_POST[$p])) return $_POST[$p];
        if (isset($_GET[$p])) return $_GET[$p];
        return null;
    }
}
if (!function_exists("generarDSNSistema")) { function generarDSNSistema($u, $d, $b = "") { return "fake://$d"; } }
if (!function_exists("obtenerClaveAMIAdmin")) { function obtenerClaveAMIAdmin() { return "secret"; } }
');
$json = is_file("$framework/libs/JSON.php") ? var_export("$framework/libs/JSON.php", TRUE) : 'NULL';
file_put_contents("$fakelibs/libs/paloSantoJSON.class.php", '<?php
$f = '.$json.';
if (!is_null($f)) require_once $f;
if (!class_exists("Services_JSON")) { class Services_JSON { function encode($v) { return json_encode($v); } } }
');
set_include_path($fakelibs.PATH_SEPARATOR.get_include_path());

class paloDB
{
    public $errMsg = '';
    public $queries = array();
    function __construct($dsn) {}
    function genQuery($sql, $params = array()) { $this->queries[] = $sql; return TRUE; }
    function getFirstRowQuery($sql, $assoc = FALSE, $params = array()) { return array(); }
    function fetchTable($sql, $assoc = FALSE, $params = array()) { return array(); }
    function beginTransaction() {}
    function commit() {}
    function rollBack() {}
}

$_SESSION = array();
require_once "$module/libs/paloInterfaceSSE.class.php";
require_once "$module/libs/paloServerSentEvents.class.php";
require_once "$module/libs/paloEndpointConfigStatus.class.php";
require_once "$module/libs/paloEndpointScanStatus.class.php";
if (is_file("$module/libs/endpointconfig.lib.php")) require_once "$module/libs/endpointconfig.lib.php";

// Implementación que registra el estado que handle() le da
class RecordingSSE extends paloInterfaceSSE
{
    public static $seen = array();
    function findInitialStateDifferences(&$state, &$jsonResponse)
    {
        self::$seen[] = $state;
        $jsonResponse['endpointchanges'] = array(array('quit', NULL));
        return FALSE;
    }
    function waitForEvents() { return TRUE; }
    function findEventStateDifferences(&$state, &$jsonResponse) { return FALSE; }
}

function run_handle()
{
    ob_start(); ob_start();
    $sse = new paloServerSentEvents('endpoint_configurator', 'RecordingSSE');
    $sse->handle();
    $inner = ob_get_clean();
    return ob_get_clean().$inner;
}

/* ----------------------------------------------------------------- tests */

section('clientstate from the request', function () use ($scratch) {
    $_SESSION = array();
    $_GET = array();
    $_POST = array('clientstate' => array('configLog' => '/etc/passwd', 'scanSocket' => "$scratch/evil.sock"));
    RecordingSSE::$seen = array();
    $out = run_handle();
    check('state sent by the client never reaches the monitor', count(RecordingSSE::$seen) == 0,
        'monitor received: '.json_encode(RecordingSSE::$seen));
    check('request without hash answers mismatch', strpos($out, 'mismatch') !== FALSE, $out);

    // Incluso con un hash válido, un parámetro clientstate se ignora
    $state = array('endpoints' => array(), 'configLog' => NULL, 'logOffset' => 0, 'scanSocket' => NULL);
    $hash = paloServerSentEvents::generarEstadoHash('endpoint_configurator', $state);
    $_POST = array('clientstatehash' => $hash,
        'clientstate' => array('configLog' => '/etc/shadow'));
    RecordingSSE::$seen = array();
    run_handle();
    check('valid hash: the monitor gets the session state',
        count(RecordingSSE::$seen) == 1 && RecordingSSE::$seen[0] === $state,
        json_encode(RecordingSSE::$seen));

    $_POST = array('clientstatehash' => md5('other'));
    RecordingSSE::$seen = array();
    $out = run_handle();
    check('wrong hash answers mismatch without monitoring',
        count(RecordingSSE::$seen) == 0 && strpos($out, 'mismatch') !== FALSE, $out);
    $_POST = array();
});

section('config log confinement', function () use ($scratch) {
    // Un archivo fuera del directorio privado del módulo no debe leerse ni eliminarse
    $victim = "$scratch/victim.log";
    file_put_contents($victim, "2024-01-01 00:00:00 : INFO: END ENDPOINT CONFIGURATION\n");
    $state = array('endpoints' => array(), 'configLog' => $victim, 'logOffset' => 0);
    $resp = array();
    $mon = new paloEndpointConfigStatus();
    $mon->findInitialStateDifferences($state, $resp);
    $mon->shutdown();
    check('foreign progress log not unlinked', is_file($victim));
    check('foreign progress log not monitored', is_null($state['configLog']), json_encode($state));

    $state = array('endpoints' => array(), 'configLog' => '/etc/passwd', 'logOffset' => 0);
    $resp = array();
    $mon = new paloEndpointConfigStatus();
    $keep = $mon->findInitialStateDifferences($state, $resp);
    $mon->shutdown();
    check('/etc/passwd is not opened', $keep === FALSE && is_null($state['configLog']), json_encode($resp));

    // El propio registro del módulo se lee y se elimina al final
    $own = endpointconfigNewConfigLog();
    check('own progress log created in the private directory',
        is_string($own) && strpos($own, "$scratch/tlania-endpointconfig/endpointconfig-") === 0, (string)$own);
    check('private directory is 0700', (fileperms("$scratch/tlania-endpointconfig") & 0777) == 0700);
    file_put_contents($own, "2024-01-01 00:00:00 : INFO: END ENDPOINT CONFIGURATION\n");
    $state = array('endpoints' => array(), 'configLog' => $own, 'logOffset' => 0);
    $resp = array();
    $mon = new paloEndpointConfigStatus();
    $mon->findInitialStateDifferences($state, $resp);
    check('own progress log consumed and removed', !file_exists($own) && is_null($state['configLog']));
    check('quit reported', isset($resp['endpointchanges'][0][0]) && $resp['endpointchanges'][0][0] == 'quit');

    check('path validator: traversal refused',
        !endpointconfigIsConfigLogPath("$scratch/tlania-endpointconfig/../victim.log"));
    check('path validator: trailing newline refused',
        !endpointconfigIsConfigLogPath("$scratch/tlania-endpointconfig/endpointconfig-abcdef\n"));
});

section('finished configuration without a progress stream', function () use ($scratch) {
    /* El estado "configuration in progress" solo lo limpiaba el flujo de progreso
     * del navegador: con la página cerrada, todo escaneo o configuración posterior
     * fallaba con "There is an endpoint configuration in progress" hasta
     * cerrar sesión (encontrado en un servidor real). */
    check('endpointconfigActiveConfigLog exists', function_exists('endpointconfigActiveConfigLog'));
    if (!function_exists('endpointconfigActiveConfigLog')) return;
    $m = 'endpoint_configurator';
    $saved = array();
    $save = function ($s) use (&$saved) { $saved[] = $s; };

    $log = endpointconfigNewConfigLog();
    file_put_contents($log, "2026-11-19 10:44:26 : INFO: (tlania-endpointconfig) BEGIN ENDPOINT CONFIGURATION\n");
    $_SESSION[$m] = array('estadoCliente' => array('configLog' => $log, 'logOffset' => 0));
    check('running configuration stays in progress', endpointconfigActiveConfigLog($m, $save) === $log && is_file($log) && !$saved);

    file_put_contents($log, "2026-11-19 10:44:27 : INFO: (tlania-endpointconfig) END ENDPOINT CONFIGURATION\n", FILE_APPEND);
    check('finished configuration is no longer in progress', is_null(endpointconfigActiveConfigLog($m, $save)));
    check('finished configuration: state cleared, log saved once and removed',
        is_null(endpointconfigSessionState($m, 'configLog')) && count($saved) == 1
        && strpos($saved[0], 'END ENDPOINT CONFIGURATION') !== FALSE && !file_exists($log), json_encode($saved));

    $_SESSION[$m]['estadoCliente']['configLog'] = "$scratch/tlania-endpointconfig/endpointconfig-gone99";
    check('vanished log is not in progress', is_null(endpointconfigActiveConfigLog($m, $save)) && count($saved) == 1);
    $_SESSION[$m]['estadoCliente']['configLog'] = '/etc/passwd';
    check('foreign path is not in progress', is_null(endpointconfigActiveConfigLog($m, $save))
        && is_null(endpointconfigSessionState($m, 'configLog')));
    unset($_SESSION[$m]);
});

section('scan socket confinement', function () use ($scratch) {
    $path = "$scratch/evil.sock";
    $server = stream_socket_server("unix://$path", $errno, $errstr);
    check('test socket listening', $server !== FALSE, "$errno $errstr");
    if ($server === FALSE) return;
    stream_set_blocking($server, FALSE);

    $state = array('endpoints' => array(), 'scanSocket' => $path);
    $resp = array('endpointchanges' => array());
    $mon = new paloEndpointScanStatus();
    $keep = $mon->findInitialStateDifferences($state, $resp);
    $conn = @stream_socket_accept($server, 0);
    check('socket outside /run/detect_endpoints-* never connected', $conn === FALSE);
    check('scan treated as finished', $keep === FALSE && is_null($state['scanSocket']));
    if ($conn) fclose($conn);
    fclose($server);
    @unlink($path);

    check('validator accepts the detect_endpoints contract',
        endpointconfigIsScanSocketPath('/run/detect_endpoints-aB3_x9Zq/scan.sock'));
    foreach (array('/tmp/detect_endpoints_1.sock', '/run/detect_endpoints-aB3_x9Zq/../x/scan.sock',
        "/run/detect_endpoints-aB3_x9Zq/scan.sock\n", '/run/detect_endpoints-short/scan.sock',
        '/run/detect_endpoints-aB3_x9Zq/other.sock', NULL, array()) as $bad) {
        check('validator refuses '.json_encode($bad), !endpointconfigIsScanSocketPath($bad));
    }
});

exit($failures == 0 ? 0 : 1);
