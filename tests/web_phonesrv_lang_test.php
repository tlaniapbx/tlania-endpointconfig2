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
 * phonesrv.php y contacts.php (servicio XML que navegan los teléfonos) cargan el
 * catálogo de idioma del framework y el de endpoint_configurator para el idioma
 * configurado del sistema (inglés si no hay traducción), sin sesión de la GUI.
 *
 * Cada entrada se ejecuta en un proceso PHP hijo con TLANIA_BASE apuntando a un
 * docroot temporal: misc.lib.php simulado con load_language(),
 * load_language_module(), _tr() y get_language() de la misma semántica que el
 * framework (get_language() devuelve EPC_TEST_LANG en vez de leer la base de
 * settings), los archivos lang/ reales del módulo, un catálogo de framework
 * simulado y un fabricante simulado que imprime cadenas traducidas.
 *
 * Uso: php tests/web_phonesrv_lang_test.php
 *        EPC_REPO=<otra copia> php tests/web_phonesrv_lang_test.php
 * Imprime una línea PASS/FAIL por aserción; termina con 1 cuando alguna aserción falla.
 */
error_reporting(E_ALL);

$repo = getenv('EPC_REPO') ? rtrim(getenv('EPC_REPO'), '/') : dirname(__DIR__);
$module = "$repo/modules/endpoint_configurator";
$scratch = rtrim(sys_get_temp_dir(), '/').'/epc-phonesrv-lang-'.bin2hex(random_bytes(6));
foreach (array('html/libs', 'html/configs', 'html/lang', 'html/modules/endpoint_configurator/lang', 'phonesrv/vendor') as $d)
    mkdir("$scratch/$d", 0700, TRUE);
register_shutdown_function(function () use ($scratch) { exec('rm -rf '.escapeshellarg($scratch)); });

$failures = 0;
function check($name, $ok, $detail = '')
{
    global $failures;
    if ($ok) {
        echo "PASS: $name\n";
    } else {
        $failures++;
        echo "FAIL: $name".($detail !== '' ? " ($detail)" : '')."\n";
    }
}

// Framework simulado. Las funciones de idioma siguen al framework
// (libs/misc.lib.php): en.lang primero y luego el idioma elegido encima.
file_put_contents("$scratch/html/libs/misc.lib.php", '<?php
function load_default_timezone() {}
function generarDSNSistema($u, $d, $b = "") { return "fake://$d"; }
function get_language($ruta_base = "") { $l = getenv("EPC_TEST_LANG"); return ($l === false || $l === "") ? "en" : $l; }
function load_language($ruta_base = "")
{
    $lang = get_language($ruta_base);
    include_once $ruta_base."lang/en.lang";
    $lang_file = $ruta_base."lang/$lang.lang";
    if ($lang != "en" && file_exists($lang_file)) {
        $arrLangEN = $arrLang;
        include_once $lang_file;
        $arrLang = array_merge($arrLangEN, $arrLang);
    }
}
function load_language_module($module_id, $ruta_base = "")
{
    global $arrLang, $arrLangModule;
    if (!isset($arrLangModule)) $arrLangModule = array();
    if (!isset($arrLang)) $arrLang = array();
    $lang = get_language($ruta_base);
    include_once $ruta_base."modules/$module_id/lang/en.lang";
    $lang_file = $ruta_base."modules/$module_id/lang/$lang.lang";
    if ($lang != "en" && file_exists($lang_file)) {
        $arrLangEN = $arrLangModule;
        include_once $lang_file;
        $arrLangModule = array_merge($arrLangEN, $arrLangModule);
    }
    $arrLang = array_merge($arrLang, $arrLangModule);
}
function _tr($s) { global $arrLang; return isset($arrLang[$s]) ? $arrLang[$s] : $s; }
');
file_put_contents("$scratch/html/configs/default.conf.php", '<?php $arrConf["tlania_dsn"]["acl"] = "fake://acl";');
file_put_contents("$scratch/html/libs/paloSantoDB.class.php", '<?php
class paloDB {
    public $errMsg = "";
    function __construct($dsn) {}
    function genQuery($sql, $p = array()) { return TRUE; }
    // Endpoint con token 32 x "a", fabricante Fake
    function getFirstRowQuery($sql, $assoc = FALSE, $p = array()) {
        return ($p == array(str_repeat("a", 32))) ? array("name" => "Fake", "id" => 7) : array();
    }
}
');
file_put_contents("$scratch/html/libs/paloSantoACL.class.php", '<?php
class paloACL {
    function __construct($db) {}
    function checkPassword($user, $plain) { return $user === "100" && $plain === "secret"; }
    function getUserExtension($user) { return $user === "100" ? "100" : NULL; }
}
');
// Catálogo del framework simulado: una cadena que solo existe ahí
file_put_contents("$scratch/html/lang/en.lang", '<?php global $arrLang; $arrLang = array("Framework only" => "Framework only");');
file_put_contents("$scratch/html/lang/es.lang", '<?php global $arrLang; $arrLang = array("Framework only" => "Solo del framework");');
// Catálogos reales del módulo
foreach (glob("$module/lang/*.lang") as $f) copy($f, "$scratch/html/modules/endpoint_configurator/lang/".basename($f));
file_put_contents("$scratch/phonesrv/vendor/Fake.class.php", '<?php
class Fake {
    function __construct($db, $base) {}
    function setGlobalScope($g) {}
    function handle($id, $path) {
        echo "SERVE $id|"._tr("Phone Directory")."|"._tr("Please select one")."|"._tr("Framework only");
    }
}
');

// Las entradas con TLANIA_BASE en el árbol temporal, ejecutadas desde phonesrv/
foreach (array('phonesrv.php', 'contacts.php') as $entry) {
    $code = (string)@file_get_contents("$module/phonesrv/$entry");
    $patched = str_replace("define('TLANIA_BASE', '/var/www/html/');", "define('TLANIA_BASE', ".var_export("$scratch/html/", TRUE).");", $code);
    check("$entry found and TLANIA_BASE patched", $code !== '' && $patched !== $code);
    file_put_contents("$scratch/phonesrv/$entry", $patched);
}
file_put_contents("$scratch/phonesrv/wrap.php", '<?php
$_SERVER["PATH_INFO"] = getenv("PATH_INFO_TEST");
$_SERVER["SERVER_ADDR"] = "127.0.0.1";
require getenv("ENTRY_TEST");
');
function serve($entry, $pathInfo, $lang)
{
    global $scratch;
    $env = array('PATH_INFO_TEST' => $pathInfo, 'ENTRY_TEST' => $entry, 'EPC_TEST_LANG' => $lang);
    $p = proc_open(array(PHP_BINARY, '-d', 'error_reporting=E_ALL', '-d', 'display_errors=stderr', 'wrap.php'),
        array(0 => array('file', '/dev/null', 'r'), 1 => array('pipe', 'w'), 2 => array('pipe', 'w')),
        $pipes, "$scratch/phonesrv", $env);
    $out = stream_get_contents($pipes[1]);
    $err = stream_get_contents($pipes[2]);
    fclose($pipes[1]);
    fclose($pipes[2]);
    proc_close($p);
    return array($out, $err);
}

$cases = array(
    array('phonesrv.php', '/Fake/GLOBAL/directory', 'SERVE |'),
    array('phonesrv.php', '/Fake/'.str_repeat('a', 32).'/directory', 'SERVE 7|'),
    array('contacts.php', '/Fake/100:secret/directory', 'SERVE exten100|'),
);
foreach ($cases as $c) {
    list($entry, $path, $prefix) = $c;
    list($out, $err) = serve($entry, $path, 'es');
    check("$entry $path: Spanish module strings when the language is es",
        $out === $prefix.'Directorio telefónico|Seleccione una opción|Solo del framework', trim($out.$err));
    check("$entry $path (es): no PHP messages", $err === '', $err);
    list($out, $err) = serve($entry, $path, 'en');
    check("$entry $path: English strings when the language is en",
        $out === $prefix.'Phone Directory|Please select one|Framework only', trim($out.$err));
    list($out, $err) = serve($entry, $path, 'xx');
    check("$entry $path: English fallback for a language without a catalog",
        $out === $prefix.'Phone Directory|Please select one|Framework only', trim($out.$err));
    check("$entry $path (xx): no PHP messages", $err === '', $err);
}

// La autorización no cambia: los tokens inválidos siguen rechazados sin servir nada
foreach (array(
    array('phonesrv.php', '/Fake/nothex/directory', 'Invalid hash'),
    array('phonesrv.php', '/Fake/'.str_repeat('b', 32).'/directory', 'Invalid hash'),
    array('contacts.php', '/Fake/100:wrong/directory', 'Invalid hash'),
    ) as $c) {
    list($out, $err) = serve($c[0], $c[1], 'es');
    check("$c[0] $c[1]: still refused, nothing served",
        strpos($out, 'SERVE') === FALSE && strpos($out, $c[2]) !== FALSE, trim($out.$err));
}

echo ($failures == 0) ? "ALL PASS\n" : "$failures FAILURE(S)\n";
exit($failures == 0 ? 0 : 1);
