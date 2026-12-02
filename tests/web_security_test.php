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
 * Prueba de regresión de las correcciones de seguridad web de endpoint_configurator.
 *
 * Cubre:
 *  - CSRF: toda acción que cambia el estado (scanStart, scanCancel, configStart,
 *    forgetSelected, setEndpointModel, upload, standard_saveDetails, acciones
 *    desconocidas) necesita POST y el token de sesión; las acciones de solo lectura pasan; los
 *    flujos de eventos aceptan un token de solo lectura derivado en la URL; index.php ejecuta la
 *    protección antes de despachar y la página/JS envían el token.
 *  - Validación anclada: una MAC con salto de línea final o texto adicional es
 *    rechazada por ingresarEndpoints() antes de cualquier escritura en la base de datos; los validadores de IPv4 y
 *    máscara de escaneo están anclados.
 *  - phonesrv: el token GLOBAL sirve solo el directorio de extensiones internas
 *    (sin contactos externos/públicos, sin usuario asignado a partir de un nombre Cisco SEP); un
 *    token por endpoint conserva ambos directorios; los errores de DB no se imprimen;
 *    BaseVendorResource ejecuta su constructor en PHP 8.
 *  - Sin advertencias, avisos ni deprecaciones de PHP (E_ALL).
 *
 * El framework, paloDB y la libreta de direcciones se reemplazan por simulaciones escritas en
 * un directorio temporal; no se necesita instalación de Tlania, Asterisk ni de base de datos.
 *
 * Uso: php tests/web_security_test.php
 *        EPC_REPO=<otra copia> php tests/web_security_test.php   (probar otro árbol)
 * Imprime una línea PASS/FAIL por aserción; termina con 1 cuando alguna aserción falla.
 * Los archivos temporales viven en un directorio nuevo bajo el directorio temporal del sistema y se
 * eliminan al salir.
 */

error_reporting(E_ALL);
$php_messages = array();
set_error_handler(function ($errno, $errstr, $errfile, $errline) {
    if (!(error_reporting() & $errno)) return true;
    if (strpos($errstr, 'Cannot modify header information') === 0) return true;
    $GLOBALS['php_messages'][] = "$errstr at ".basename($errfile).":$errline";
    return true;
});

$repo = getenv('EPC_REPO') ? rtrim(getenv('EPC_REPO'), '/') : dirname(__DIR__);
$module = "$repo/modules/endpoint_configurator";
$scratch = rtrim(sys_get_temp_dir(), '/').'/epc-sec-'.bin2hex(random_bytes(6));
mkdir($scratch, 0700);
register_shutdown_function(function () use ($scratch) { exec('rm -rf '.escapeshellarg($scratch)); });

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

// Docroot de Tlania simulado: bibliotecas del framework y el módulo de libreta de direcciones
$docroot = "$scratch/html/";
foreach (array('libs', 'configs', 'modules/address_book/libs', 'modules/address_book/configs') as $d)
    mkdir($docroot.$d, 0700, TRUE);
file_put_contents($docroot.'libs/misc.lib.php', '<?php
if (!function_exists("_tr")) { function _tr($s) { return $s; } }
if (!function_exists("generarDSNSistema")) { function generarDSNSistema($u, $d, $b = "") { return "fake://$d"; } }
if (!function_exists("get_language")) { function get_language() { return "en"; } }
');
file_put_contents($docroot.'libs/paloSantoValidar.class.php', '<?php
if (!class_exists("PaloValidar")) { class PaloValidar { public $arrErrores = array(); function validar($n, $v, $t, $e = "") { return TRUE; } } }
');
file_put_contents($docroot.'configs/default.conf.php', '<?php
$arrConf["tlania_dsn"]["acl"] = "fake://acl";
');
file_put_contents($docroot.'modules/address_book/configs/default.conf.php', '<?php
$arrConfModule = array("dsn_conn_database" => "fake://address_book");
');
file_put_contents($docroot.'modules/address_book/libs/paloSantoAdressBook.class.php', '<?php
class paloAdressBook
{
    public static $calls = array();
    public $_DB;
    function __construct($dsn) { $this->_DB = new stdClass; $this->_DB->errMsg = "SECRET-DB-ERROR"; }
    function getDeviceFreePBX_Completed($dsn, $l, $o, $f, $p) {
        self::$calls[] = "internal";
        return $GLOBALS["ab_fail"] ? NULL : array(array("name" => "Alice", "work_phone" => "101", "id" => "101"));
    }
    function getAddressBook($l, $o, $f, $p, $c, $id_user) {
        self::$calls[] = "external:".var_export($id_user, TRUE);
        return array(array("name" => "Public", "last_name" => "Contact", "work_phone" => "5551234", "id" => 1));
    }
}
');
$ab_fail = FALSE;
define('TLANIA_BASE', $docroot);
set_include_path($docroot.PATH_SEPARATOR.get_include_path());
$arrConf = array();

class paloDB
{
    public $errMsg = '';
    public $connStatus = FALSE;
    public $writes = array();
    public $rows = array();     // regex => fila para getFirstRowQuery
    function __construct($dsn = NULL) {}
    function genQuery($sql, $params = array()) {
        if (preg_match('/^\s*(INSERT|UPDATE|DELETE)/i', $sql)) $this->writes[] = $sql;
        return TRUE;
    }
    function getFirstRowQuery($sql, $assoc = FALSE, $params = array()) {
        foreach ($this->rows as $re => $row) if (preg_match($re, $sql)) return $row;
        return array();
    }
    function fetchTable($sql, $assoc = FALSE, $params = array()) { return array(); }
    function getLastInsertId() { return 7; }
    function beginTransaction() {}
    function commit() {}
    function rollBack() {}
}

require_once 'libs/misc.lib.php';
require_once 'libs/paloSantoValidar.class.php';
$session_lib = "$module/libs/endpointconfig.lib.php";
if (is_file($session_lib)) require_once $session_lib;

// phonesrv.php carga las clases de fabricante en el nivel superior desde su propio directorio
ini_set('error_log', "$scratch/php-error.log");
$cwd = getcwd();
chdir("$module/phonesrv");
require_once "$module/phonesrv/vendor/BaseVendorResource.class.php";
require_once "$module/phonesrv/vendor/Cisco.class.php";
chdir($cwd);

/* ----------------------------------------------------------------- tests */

section('csrf', function () use ($module) {
    check('CSRF guard exists', function_exists('endpointconfigCsrfGuard'));
    if (!function_exists('endpointconfigCsrfGuard')) return;
    $_SESSION = array();
    $token = endpointconfigCsrfToken();
    check('token is 64 hex chars from a CSPRNG', preg_match('/^[0-9a-f]{64}$/D', $token) === 1);

    $writes = array('scanStart', 'scanCancel', 'configStart', 'forgetSelected', 'setEndpointModel',
        'upload', 'standard_saveDetails', 'someUnknownAction');
    foreach ($writes as $a) {
        $_POST = array(); $_GET = array(); unset($_SERVER['HTTP_X_CSRF_TOKEN']);
        check("$a: POST without token refused", !is_null(endpointconfigCsrfGuard($a, 'POST')));
        $_SERVER['HTTP_X_CSRF_TOKEN'] = str_repeat('0', 64);
        check("$a: POST with wrong token refused", !is_null(endpointconfigCsrfGuard($a, 'POST')));
        $_SERVER['HTTP_X_CSRF_TOKEN'] = $token;
        check("$a: GET with valid token refused", !is_null(endpointconfigCsrfGuard($a, 'GET')));
        check("$a: POST with header token accepted", is_null(endpointconfigCsrfGuard($a, 'POST')));
        unset($_SERVER['HTTP_X_CSRF_TOKEN']);
        $_POST = array('endpointconfig_csrf' => $token);
        check("$a: POST with form token accepted", is_null(endpointconfigCsrfGuard($a, 'POST')));
        $_POST = array(); $_GET = array('endpointconfig_csrf' => $token);
        check("$a: token in the query string not accepted for writes",
            !is_null(endpointconfigCsrfGuard($a, 'POST')));
        $_POST = array('endpointconfig_csrf' => array($token));
        $_GET = array();
        check("$a: array token refused", !is_null(endpointconfigCsrfGuard($a, 'POST')));
    }
    $_POST = array(); $_GET = array();
    foreach (array('loadModels', 'loadStatus', 'loadEndpoints', 'loadUnassignedAccounts',
        'getConfigLog', 'download', 'standard_loadDetails', NULL) as $a) {
        check('read-only '.var_export($a, TRUE).' allowed with GET', is_null(endpointconfigCsrfGuard($a, 'GET')));
    }
    /* EventSource solo puede enviar el token en la URL, donde llega a los logs
     * y a las cabeceras Referer: los flujos toman un token separado derivado del
     * token de sesión (no puede convertirse de vuelta en él), nunca el token de escritura. */
    check('stream token helper exists', function_exists('endpointconfigStreamToken'));
    $stream = function_exists('endpointconfigStreamToken') ? endpointconfigStreamToken() : '';
    check('stream token is 64 hex chars and differs from the write token',
        preg_match('/^[0-9a-f]{64}$/D', $stream) === 1 && $stream !== $token);
    foreach (array('scanStatus', 'configStatus') as $a) {
        $_GET = array();
        check("$a: stream without token refused", !is_null(endpointconfigCsrfGuard($a, 'GET')));
        $_GET = array('endpointconfig_stream' => $stream);
        check("$a: stream with the stream token in the URL accepted", is_null(endpointconfigCsrfGuard($a, 'GET')));
        $_GET = array('endpointconfig_csrf' => $token);
        check("$a: the write token is not accepted in the URL", !is_null(endpointconfigCsrfGuard($a, 'GET')));
        $_GET = array(); $_SERVER['HTTP_X_CSRF_TOKEN'] = $token;
        check("$a: header token (long polling) accepted", is_null(endpointconfigCsrfGuard($a, 'GET')));
        unset($_SERVER['HTTP_X_CSRF_TOKEN']);
    }
    foreach (array('scanStart', 'configStart') as $a) {
        $_GET = array(); $_POST = array('endpointconfig_stream' => $stream);
        check("$a: the stream token never authorizes a write", !is_null(endpointconfigCsrfGuard($a, 'POST')));
        $_POST = array();
    }
    $_GET = array();
    $_SESSION = array();
    $_POST = array('endpointconfig_csrf' => $token);
    check('token of another session refused', !is_null(endpointconfigCsrfGuard('configStart', 'POST')));
    $_POST = array();

    $index = file_get_contents("$module/index.php");
    $g = strpos($index, 'endpointconfigCsrfGuard(');
    $d = strpos($index, 'call_user_func($h');
    check('index.php runs the guard before dispatching', $g !== FALSE && $d !== FALSE && $g < $d);
    $js = file_get_contents("$module/themes/default/js/javascript.js");
    check('JS sends X-CSRF-Token on AJAX', strpos($js, "setRequestHeader('X-CSRF-Token'") !== FALSE);
    check('JS sends the stream token (not the write token) to both event streams',
        substr_count($js, 'endpointconfig_stream: endpointconfig_stream') >= 2
        && substr_count($js, 'endpointconfig_csrf: endpointconfig_csrf') == 1);  // solo subidas
    check('page publishes the stream token', strpos(file_get_contents("$module/themes/default/reporte_endpoints.tpl"), 'var endpointconfig_stream = {$STREAM_TOKEN_JSON};') !== FALSE);
    check('JS sends the token with uploads', strpos($js, 'customParams: { endpointconfig_csrf') !== FALSE);
    $tpl = file_get_contents("$module/themes/default/reporte_endpoints.tpl");
    check('legacy upload form carries the token', strpos($tpl, '{$CSRF_INPUT}') !== FALSE);
});

section('anchored validation', function () use ($module, $repo) {
    check('MAC validator exists', function_exists('endpointconfigValidMac'));
    if (function_exists('endpointconfigValidMac')) {
        check('MAC accepted', endpointconfigValidMac('00:1A:2b:3c:4D:5e'));
        foreach (array("00:1a:2b:3c:4d:5e\n", '00:1a:2b:3c:4d:5e:66', '00:1a:2b:3c:4d', 'x00:1a:2b:3c:4d:5e', NULL) as $bad)
            check('MAC refused '.json_encode($bad), !endpointconfigValidMac($bad));
        check('IPv4 accepted', endpointconfigValidIPv4('192.168.1.10'));
        foreach (array("192.168.1.10\n", '192.168.1.256', '192.168.1', '1.2.3.4 ', '1.2.3.4/24') as $bad)
            check('IPv4 refused '.json_encode($bad), !endpointconfigValidIPv4($bad));
        check('scan mask accepted', endpointconfigValidScanMask('192.168.1.0/24'));
        foreach (array("192.168.1.0/24\n", '192.168.1.0/33', '0.0.0.0/0', '192.168.1.0/24; rm -rf /', '192.168.1.0') as $bad)
            check('scan mask refused '.json_encode($bad), !endpointconfigValidScanMask($bad));
    }

    // ingresarEndpoints() debe rechazar la MAC antes de escribir nada
    require_once "$module/libs/paloSantoEndpoints.class.php";
    $cwd = getcwd();
    chdir("$repo/modules");
    foreach (array("00:1a:2b:3c:4d:5e\n", '00:1a:2b:3c:4d:5e,evil') as $mac) {
        $o = new paloSantoEndpoints();
        $db = new paloDB();
        $db->rows = array('/manufacturer\.name = \?/' => array('id_manufacturer' => 1, 'id_model' => 2, 'detail_dialog' => 'standard'));
        $rp = new ReflectionProperty('paloSantoEndpoints', '_db');
        $rp->setValue($o, $db);
        $lista = array(array('mac_address' => $mac, 'name_manufacturer' => 'Yealink', 'name_model' => 'T21',
            'accounts' => array(), 'properties' => array()));
        $r = $o->ingresarEndpoints('endpoint_configurator', $lista);
        check('ingresarEndpoints refuses MAC '.json_encode($mac), is_null($r) && strpos((string)$o->getErrMsg(), 'Invalid MAC') === 0,
            'result '.json_encode($r).' error '.$o->getErrMsg());
        check('no database write for MAC '.json_encode($mac), count($db->writes) == 0, implode(' | ', $db->writes));
    }

    $o = new paloSantoEndpoints();
    $db = new paloDB();
    $db->rows = array('/manufacturer\.name = \?/' => array('id_manufacturer' => 1, 'id_model' => 2, 'detail_dialog' => 'standard'));
    $rp = new ReflectionProperty('paloSantoEndpoints', '_db');
    $rp->setValue($o, $db);
    $ep = array('mac_address' => '00:1a:2b:3c:4d:5e', 'name_manufacturer' => 'Yealink', 'name_model' => 'T21',
        'accounts' => array(), 'properties' => array());
    $lista = array($ep, $ep);
    $r = $o->ingresarEndpoints('endpoint_configurator', $lista);
    check('duplicate MAC in one upload refused', is_null($r) && strpos((string)$o->getErrMsg(), 'Duplicate MAC') === 0,
        (string)$o->getErrMsg());
    chdir($cwd);
});

section('configuration needs a known IP', function () use ($module, $repo) {
    /* configStart informaba éxito sin hacer nada cuando ningún endpoint seleccionado
     * tenía una dirección obtenida de un escaneo de red (p. ej. cargado por CSV),
     * encontrado en un servidor real: la selección ahora falla con un mensaje claro. */
    require_once "$module/libs/paloSantoEndpoints.class.php";
    $o = new paloSantoEndpoints();
    $db = new paloDB();
    $db->rows = array('/COUNT\(\*\) AS n FROM endpoint WHERE selected = 1/' => array('n' => 0));
    $rp = new ReflectionProperty('paloSantoEndpoints', '_db');
    $rp->setValue($o, $db);
    $r = $o->iniciarConfiguracionEndpoints(array('5'));
    check('configuration refused when no selected endpoint has a known IP', is_null($r)
        && strpos((string)$o->getErrMsg(), 'known IP address') !== FALSE, 'result '.json_encode($r).' error '.$o->getErrMsg());
});

section('stale scan state', function () use ($module) {
    /* El estado "scan in progress" solo lo limpiaba el flujo de progreso del
     * navegador: con la página cerrada durante un escaneo, todo escaneo o
     * configuración posterior fallaba con "There is a network scan in progress" hasta
     * cerrar sesión, y cancelar no lo limpiaba (encontrado en un servidor real). */
    check('endpointconfigActiveScanSocket exists', function_exists('endpointconfigActiveScanSocket'));
    if (!function_exists('endpointconfigActiveScanSocket')) return;
    $_SESSION['endpoint_configurator'] = array('estadoCliente' => array(
        'scanSocket' => '/run/detect_endpoints-AbCd1234/scan.sock', 'endpoints' => array()));
    check('finished scan (socket directory gone) is not in progress',
        is_null(endpointconfigActiveScanSocket('endpoint_configurator')));
    check('finished scan state is cleared from the session',
        is_null(endpointconfigSessionState('endpoint_configurator', 'scanSocket')));
    $_SESSION['endpoint_configurator']['estadoCliente']['scanSocket'] = '/tmp/evil.sock';
    check('invalid socket path is never reported as a scan',
        is_null(endpointconfigActiveScanSocket('endpoint_configurator')));
    unset($_SESSION['endpoint_configurator']);
    check('no session state: no scan', is_null(endpointconfigActiveScanSocket('endpoint_configurator')));
    $idx = file_get_contents("$module/index.php");
    check('index.php: scan state always read through endpointconfigActiveScanSocket',
        strpos($idx, 'endpointconfigSessionState($module_name, \'scanSocket\')') === FALSE
        && substr_count($idx, 'endpointconfigActiveScanSocket($module_name)') >= 4);
});

section('model change keeps pjsip accounts', function () use ($repo) {
    // Los modelos declaran solo max_sip_accounts; las cuentas pjsip cuentan contra él.
    eval('class ModelDB extends paloDB {
        public $accounts = array();
        function getFirstRowQuery($sql, $assoc = FALSE, $params = array()) {
            if (strpos($sql, "max_accounts") !== FALSE)
                return array("id_endpoint" => 5, "id_old_model" => 1, "id_new_model" => 2, "max_accounts" => 3);
            if (strpos($sql, "model_properties") !== FALSE)
                return ($params[1] == "max_sip_accounts") ? array("property_value" => "2") :
                    (($params[1] == "max_iax2_accounts") ? array("property_value" => "1") : array());
            return parent::getFirstRowQuery($sql, $assoc, $params);
        }
        function fetchTable($sql, $assoc = FALSE, $params = array()) {
            if (strpos($sql, "endpoint_account") === FALSE) return array();
            $techs = array_slice($params, 1);
            $r = array();
            foreach ($this->accounts as $a)
                if (count($techs) == 0 || in_array($a["tech"], $techs)) $r[] = array("id" => $a["id"]);
            return $r;
        }
    }');
    $cwd = getcwd();
    chdir("$repo/modules");
    $o = new paloSantoEndpoints();
    $db = new ModelDB();
    $db->accounts = array(array('id' => 11, 'tech' => 'pjsip'), array('id' => 12, 'tech' => 'pjsip'));
    $rp = new ReflectionProperty('paloSantoEndpoints', '_db');
    $rp->setValue($o, $db);
    $r = $o->asignarModeloEndpoint(5, 2);
    $deletes = array_filter($db->writes, function ($w) { return stripos($w, 'DELETE FROM endpoint_account') !== FALSE; });
    check('two pjsip accounts kept under max_sip_accounts 2', !is_null($r) && count($deletes) == 0,
        'result '.json_encode($r).' writes '.implode(' | ', $db->writes).' '.$o->getErrMsg());
    $db->accounts[] = array('id' => 13, 'tech' => 'sip');
    $db->writes = array();
    $o->asignarModeloEndpoint(5, 2);
    $deletes = array_filter($db->writes, function ($w) { return stripos($w, 'DELETE FROM endpoint_account') !== FALSE; });
    check('sip + pjsip over max_sip_accounts trims one account', count($deletes) == 1, implode(' | ', $db->writes));
    chdir($cwd);
});

section('phonesrv global token', function () use ($module) {

    eval('class ProbeVendor extends BaseVendorResource {
        function handle($id, $p) {}
        function user($id) { return $this->obtenerUsuarioTlania($id); }
        function book($u, $t) { return $this->listarAgendaTlania($u, $t); }
        function db() { return $this->_db; }
    }');
    $db = new paloDB();
    $v = new ProbeVendor($db, 'http://pbx/phonesrv.php/Probe/GLOBAL');
    check('BaseVendorResource constructor runs on PHP 8', $v->db() === $db);
    check('vendor has a global scope switch', method_exists($v, 'setGlobalScope'));
    if (!method_exists($v, 'setGlobalScope')) return;

    $v->setGlobalScope(TRUE);
    paloAdressBook::$calls = array();
    $r = $v->book(NULL, 'internal');
    check('GLOBAL: internal directory served', is_array($r['contacts']) && count($r['contacts']) == 1);
    $r = $v->book(NULL, 'external');
    check('GLOBAL: external/public contacts refused', is_null($r['contacts']) && $r['fc'] == 'FORBIDDEN');
    check('GLOBAL: address book never queried for external contacts', !in_array('external:NULL', paloAdressBook::$calls, TRUE),
        implode(',', paloAdressBook::$calls));
    check('GLOBAL: no user mapped from an endpoint id', is_null($v->user(5)));

    $v->setGlobalScope(FALSE);
    paloAdressBook::$calls = array();
    $r = $v->book(NULL, 'external');
    check('endpoint token: external directory still served', is_array($r['contacts']));

    $GLOBALS['ab_fail'] = TRUE;
    $r = $v->book(NULL, 'internal');
    check('DB error not exposed to the phone', strpos($r['fm'].$r['fd'], 'SECRET-DB-ERROR') === FALSE, $r['fd']);
    $GLOBALS['ab_fail'] = FALSE;

    // Cisco con GLOBAL y el nombre SEP de un endpoint conocido: solo interno
    $db = new paloDB();
    $db->rows = array('/FROM endpoint WHERE mac_address/' => array('id' => 5));
    $c = new Cisco($db, 'http://pbx/phonesrv.php/Cisco/GLOBAL');
    $c->setGlobalScope(TRUE);
    $_GET = array('name' => 'SEP001A2B3C4D5E');
    paloAdressBook::$calls = array();
    ob_start();
    $c->handle(NULL, array('directory'));
    $out = ob_get_clean();
    check('Cisco GLOBAL directory lists only the internal book', paloAdressBook::$calls === array('internal'),
        implode(',', paloAdressBook::$calls));
    check('Cisco GLOBAL output has no external entries', strpos($out, 'External') === FALSE, $out);
    ob_start();
    $c->handle(NULL, array('directory', 'external'));
    $out = ob_get_clean();
    check('Cisco GLOBAL external page refused', strpos($out, 'Unauthorized') !== FALSE && strpos($out, 'Public') === FALSE, $out);
    $_GET = array('name' => "SEP001A2B3C4D5E\n");
    ob_start();
    $c->handle(NULL, array('directory'));
    $out = ob_get_clean();
    check('Cisco SEP name with trailing newline refused', strpos($out, 'Invalid SEP') !== FALSE, $out);
    $_GET = array();

    $src = file_get_contents("$module/phonesrv/phonesrv.php").file_get_contents("$module/phonesrv/vendor/BaseVendorResource.class.php");
    check('phonesrv never prints errMsg', preg_match('/print\s+\$[\w>-]*errMsg/', $src) !== 1);
    $contacts = file_get_contents("$module/phonesrv/contacts.php");
    check('contacts.php checks the EXTEN:PASSWORD shape before authenticating',
        strpos($contacts, 'count($partes) != 2') !== FALSE);
    check('contacts.php authenticates the plaintext with checkPassword (no MD5 credential)',
        strpos($contacts, '$pACL->checkPassword($exten, $partes[1])') !== FALSE && strpos($contacts, 'md5(') === FALSE);
});

exit($failures == 0 ? 0 : 1);
