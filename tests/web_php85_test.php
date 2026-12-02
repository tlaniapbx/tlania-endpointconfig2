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
 * Prueba de regresión de PHP 8.5 para el módulo endpoint_configurator.
 *
 * Cubre:
 *  - Descarga/subida CSV (EndpointFile_Nested, EndpointFile_Legacy): escape
 *    RFC 4180 explícito (sin escape con barra invertida), ida y vuelta de un valor que termina en
 *    una barra invertida, líneas en blanco/comentario/cortas analizadas sin avisos.
 *  - Carga con E_ALL de cada clase del módulo y script de página (libs, diálogos,
 *    index.php, fabricantes de phonesrv) y sus constructores (los constructores
 *    estilo PHP4 nunca se llaman en PHP 8).
 *  - EndpointManager_Standard::guardarDetalles(): cuentas ordenadas y
 *    renumeradas en cada llamada, IP estática con salto de línea final rechazada.
 *  - RSS: sin SimplePie el lector de feeds devuelve un aviso, sin fatal.
 *  - Sin archivo de depuración fijo en /tmp en la clase del flujo de eventos.
 *
 * Las bibliotecas del framework, paloDB y la libreta de direcciones se reemplazan por simulaciones
 * escritas en un directorio temporal.
 *
 * Uso: php tests/web_php85_test.php
 *        EPC_REPO=<otra copia> php tests/web_php85_test.php   (probar otro árbol)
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
$framework = dirname(dirname(__DIR__)).'/tlania-framework/framework/html';
$scratch = rtrim(sys_get_temp_dir(), '/').'/epc-php85-'.bin2hex(random_bytes(6));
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

$docroot = "$scratch/html/";
foreach (array('libs', 'configs', 'modules/address_book/libs', 'modules/address_book/configs') as $d)
    mkdir($docroot.$d, 0700, TRUE);
file_put_contents($docroot.'libs/misc.lib.php', '<?php
if (!function_exists("_tr")) { function _tr($s) { return $s; } }
if (!function_exists("generarDSNSistema")) { function generarDSNSistema($u, $d, $b = "") { return "fake://$d"; } }
if (!function_exists("get_language")) { function get_language() { return "en"; } }
if (!function_exists("getParameter")) { function getParameter($p) { return isset($_POST[$p]) ? $_POST[$p] : (isset($_GET[$p]) ? $_GET[$p] : null); } }
if (!function_exists("obtenerClaveAMIAdmin")) { function obtenerClaveAMIAdmin() { return "secret"; } }
');
foreach (array('paloSantoGrid', 'paloSantoNetwork') as $c)
    file_put_contents($docroot."libs/$c.class.php", "<?php\n");
file_put_contents($docroot.'libs/paloSantoValidar.class.php', '<?php
if (!class_exists("PaloValidar")) { class PaloValidar { public $arrErrores = array(); function validar($n, $v, $t, $e = "") { return TRUE; } } }
');
$json = is_file("$framework/libs/JSON.php") ? var_export("$framework/libs/JSON.php", TRUE) : 'NULL';
file_put_contents($docroot.'libs/paloSantoJSON.class.php', '<?php
$f = '.$json.';
if (!is_null($f)) require_once $f;
if (!class_exists("Services_JSON")) { class Services_JSON { function encode($v) { return json_encode($v); } } }
');
file_put_contents($docroot.'configs/default.conf.php', '<?php
$arrConf["tlania_dsn"]["acl"] = "fake://acl";
');
file_put_contents($docroot.'modules/address_book/configs/default.conf.php', '<?php
$arrConfModule = array("dsn_conn_database" => "fake://address_book");
');
file_put_contents($docroot.'modules/address_book/libs/paloSantoAdressBook.class.php', '<?php
class paloAdressBook { function __construct($dsn) {} }
');
define('TLANIA_BASE', $docroot);
set_include_path($docroot.PATH_SEPARATOR.get_include_path());
$arrConf = array();

class paloDB
{
    public $errMsg = '';
    public $writes = array();
    public $rowFn = NULL;
    public $tableFn = NULL;
    function __construct($dsn = NULL) {}
    function genQuery($sql, $params = array()) {
        if (preg_match('/^\s*(INSERT|UPDATE|DELETE)/i', $sql)) $this->writes[] = array($sql, $params);
        return TRUE;
    }
    function getFirstRowQuery($sql, $assoc = FALSE, $params = array()) {
        return $this->rowFn ? call_user_func($this->rowFn, $sql, $params) : array();
    }
    function fetchTable($sql, $assoc = FALSE, $params = array()) {
        return $this->tableFn ? call_user_func($this->tableFn, $sql, $params) : array();
    }
    function getLastInsertId() { return 1; }
    function beginTransaction() {}
    function commit() {}
    function rollBack() {}
}

require_once 'libs/misc.lib.php';

// los fabricantes de phonesrv se cargan en el nivel superior desde el directorio phonesrv, como hace phonesrv.php
$cwd = getcwd();
chdir("$module/phonesrv");
$vendors = array();
foreach (glob("$module/phonesrv/vendor/*.class.php") as $f) {
    require_once $f;
    $vendors[] = basename($f, '.class.php');
}
chdir($cwd);
$load_messages = $php_messages;

/* ----------------------------------------------------------------- tests */

section('csv', function () use ($module, $scratch) {
    require_once "$module/libs/EndpointFile_Nested.class.php";
    require_once "$module/libs/EndpointFile_Legacy.class.php";

    $lista = array(1 => array(
        'id_manufacturer' => 1, 'name_manufacturer' => 'Yealink', 'id_model' => 2, 'name_model' => 'T21',
        'mac_address' => '00:1a:2b:3c:4d:5e',
        'properties' => array('http_password' => 'C:\\dir\\', 'note' => 'say "hi", ok'),
        'accounts' => array(array('tech' => 'pjsip', 'account' => '101', 'priority' => 1,
            'properties' => array('label' => 'back\\"slash'))),
    ));
    $nested = new EndpointFile_Nested();
    ob_start();
    $nested->generarDescargaEndpoints(NULL, $lista);
    $csv = ob_get_clean();
    file_put_contents("$scratch/nested.csv", "; comment line\n\n".$csv."\n");
    file_put_contents("$scratch/nested-raw.csv", $csv);
    check('nested CSV format detected', (bool)$nested->detectarFormato("$scratch/nested-raw.csv"));
    $r = $nested->parsearEndpoints("$scratch/nested.csv");
    check('nested CSV parsed', is_array($r) && count($r) == 1, (string)$nested->errMsg);
    if (is_array($r) && count($r) == 1) {
        check('value ending in a backslash survives the round trip',
            $r[0]['properties']['http_password'] === 'C:\\dir\\', json_encode($r[0]['properties']));
        check('quotes and commas survive the round trip', $r[0]['properties']['note'] === 'say "hi", ok');
        check('account property with backslash-quote survives',
            isset($r[0]['accounts'][0]['properties']['label']) && $r[0]['accounts'][0]['properties']['label'] === 'back\\"slash',
            json_encode($r[0]['accounts']));
    }

    file_put_contents("$scratch/legacy.csv",
        "Vendor,Model,MAC,Ext,IP\n\n;comment\nYealink,T21, 00:1a:2b:3c:4d:5e ,101\nYealink,T21,00:1a:2b:3c:4d:5f,102,10.0.0.9\n");
    $legacy = new EndpointFile_Legacy();
    check('legacy CSV format detected', (bool)$legacy->detectarFormato("$scratch/legacy.csv"));
    $r = $legacy->parsearEndpoints("$scratch/legacy.csv");
    check('legacy CSV parsed (blank, comment and short lines)', is_array($r) && count($r) == 2, (string)$legacy->errMsg);
    if (is_array($r) && count($r) == 2) {
        check('legacy MAC trimmed', $r[0]['mac_address'] === '00:1a:2b:3c:4d:5e');
        check('legacy static IP read', $r[1]['properties']['static_ip'] === '10.0.0.9');
    }
    ob_start();
    $legacy->generarDescargaEndpoints(NULL, $lista);
    $out = ob_get_clean();
    check('legacy download header row', strpos($out, "Vendor,Model,MAC,Ext") === 0, $out);

    foreach (array('EndpointFile_Nested', 'EndpointFile_Legacy') as $c) {
        $src = file_get_contents("$module/libs/$c.class.php");
        check("$c passes \$escape to every fputcsv/fgetcsv",
            preg_match_all('/\b(fputcsv|fgetcsv)\s*\(/', $src) == preg_match_all("/\b(fputcsv|fgetcsv)\s*\([^;]*'\"', ''\)/", $src));
    }
});

section('class loading', function () use ($module, $repo, $vendors, $load_messages) {
    check('phonesrv vendors load without notices', count($load_messages) == 0, implode("\n  ", $load_messages));
    require_once "$module/libs/paloInterfaceSSE.class.php";
    foreach (glob("$module/libs/*.php") as $f) require_once $f;
    require_once "$module/dialogs/standard/EndpointManager_Standard.class.php";
    require_once "$module/dialogs/standard/index.php";
    $cwd = getcwd();
    chdir("$repo/modules");
    require_once "$module/index.php";
    chdir($cwd);
    foreach (array('paloSantoEndpoints', 'paloEndpointConfigStatus', 'paloEndpointScanStatus',
        'EndpointManager_Standard', 'EndpointFile_Xml', 'EndpointFile_Nested', 'EndpointFile_Legacy',
        'Dialog_Standard', 'paloServerSentEvents') as $c) {
        check("class $c defined", class_exists($c));
    }
    check('index.php handlers defined', function_exists('handleJSON_upload') && function_exists('handleHTML_mainReport'));
    new paloEndpointConfigStatus();
    new paloEndpointScanStatus();
    new paloSantoEndpoints();
    new EndpointManager_Standard();
    foreach ($vendors as $v) {
        if ($v == 'BaseVendorResource') continue;
        $db = new paloDB();
        $o = new $v($db, 'http://pbx/x');
        $rp = new ReflectionProperty($o, '_db');
        check("vendor $v constructor stores the database", $rp->getValue($o) === $db);
    }
    if (function_exists('endpointconfigJsonForScript'))
        check('JSON for <script> escapes </script>', strpos(endpointconfigJsonForScript('</script><b>'), '</') === FALSE);
    $_FILES = array('endpointfile' => array('name' => array('a.csv'), 'tmp_name' => array('/nonexistent'),
        'size' => array(10), 'error' => array(0)));
    if (function_exists('endpointconfigUploadedFile')) {
        $u = endpointconfigUploadedFile('endpointfile');
        check('array upload field read', is_array($u) && $u['size'] == 10);
        $_FILES = array();
        check('missing upload field', is_null(endpointconfigUploadedFile('endpointfile')));
    }
    $sse = file_get_contents("$module/libs/paloServerSentEvents.class.php");
    check('no fixed /tmp debug file in the SSE class', strpos($sse, '/tmp/') === FALSE);
});

section('standard dialog save', function () {
    $db = new paloDB();
    $db->rowFn = function ($sql, $params) {
        if (strpos($sql, 'SELECT id_model FROM endpoint') === 0) return array('id_model' => 2);
        if (strpos($sql, 'SELECT max_accounts') === 0)
            return array('max_accounts' => 4, 'static_ip_supported' => 1, 'dynamic_ip_supported' => 1);
        if (strpos($sql, 'SELECT last_modified') === 0) return array('last_modified' => '2026-01-01 00:00:00');
        return array();
    };
    $db->tableFn = function ($sql, $params) {
        if (strpos($sql, 'model_properties.property_key') !== FALSE)
            return array(array('property_key' => 'max_sip_accounts', 'property_value' => '4'));
        if (strpos($sql, 'FROM asterisk.devices') !== FALSE) return array(
            array('tech' => 'pjsip', 'account' => '101', 'id_endpoint' => NULL),
            array('tech' => 'pjsip', 'account' => '102', 'id_endpoint' => NULL));
        return array();
    };
    foreach (array(1, 2) as $round) {
        $m = new EndpointManager_Standard();
        $rp = new ReflectionProperty($m, '_db');
        $rp->setValue($m, $db);
        $db->writes = array();
        $d = array('dhcp' => 'true', 'endpoint_account' => array(
            array('tech' => 'pjsip', 'account' => '102', 'priority' => '5'),
            array('tech' => 'pjsip', 'account' => '101', 'priority' => '3')));
        $r = $m->guardarDetalles(9, $d);
        $ins = array();
        foreach ($db->writes as $w) if (strpos($w[0], 'INSERT INTO endpoint_account ') === 0) $ins[] = $w[1][2].'@'.$w[1][3];
        check("save round $round: accounts renumbered by priority", !is_null($r) && $ins === array('101@1', '102@2'),
            json_encode($ins).' '.$m->getErrMsg());
    }
    $m = new EndpointManager_Standard();
    $rp = new ReflectionProperty($m, '_db');
    $rp->setValue($m, $db);
    $d = array('dhcp' => 'false', 'static_ip' => "10.0.0.5\n", 'static_mask' => '255.255.255.0', 'static_dns1' => '10.0.0.1');
    check('static IP with trailing newline refused', is_null($m->guardarDetalles(9, $d)), (string)$m->getErrMsg());
});

section('rss without simplepie', function () {
    if (class_exists('SimplePie', FALSE)) { check('SimplePie absent in the test environment', TRUE); return; }
    eval('class RssProbe extends BaseVendorResource {
        function handle($id, $p) {}
        function rss($u, &$m) { return $this->leerCanalRSS($u, $m); }
    }');
    $p = new RssProbe(new paloDB(), 'http://pbx/x');
    $msg = NULL;
    $r = $p->rss('http://example.invalid/feed', $msg);
    check('feed reader returns FALSE with a notice', $r === FALSE && strpos((string)$msg, 'SimplePie') !== FALSE, (string)$msg);
});

section('rss feeds pushed to phones (Tlania T3.5)', function () {
    eval('class RssListProbe extends BaseVendorResource {
        function handle($id, $p) {}
        function feeds() { return $this->listarCanalesRSS(); }
    }');
    $p = new RssListProbe(new paloDB(), 'http://pbx/x');
    $feeds = $p->feeds();
    $urls = implode(' ', array_map(function ($f) { return $f[1]; }, $feeds));
    check('no upstream news/events feed offered to phones', !preg_match('/issabel\.(org|com|guru)/i', $urls)
        && !isset($feeds['elastixnews']) && !isset($feeds['elastixtraining']), json_encode($feeds));
    check('the other feed is still offered unchanged', isset($feeds['wsjonline'])
        && $feeds['wsjonline'] === array("What's News - US", 'http://online.wsj.com/xml/rss/0,,3_7011,00.xml'), json_encode($feeds));
});

exit($failures == 0 ? 0 : 1);
