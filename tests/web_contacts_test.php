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
 * phonesrv/contacts.php: el AUTHTOKEN es EXTENSION:PASSWORD del usuario de Tlania
 * que posee la extensión. El usuario llamado EXTENSION debe autenticarse
 * Y tener esa extensión asignada (acl_user.extension) antes de que se
 * sirva el directorio de "extenEXTENSION".
 *
 * contacts.php se ejecuta en un proceso PHP hijo con TLANIA_BASE apuntando a un
 * directorio temporal con bibliotecas simuladas del framework (paloACL responde desde un
 * fixture) y una clase de fabricante simulada que imprime lo que se le pidió servir.
 *
 * Uso: php tests/web_contacts_test.php
 *        EPC_REPO=<otra copia> php tests/web_contacts_test.php
 * Imprime una línea PASS/FAIL por aserción; termina con 1 cuando alguna aserción falla.
 */
error_reporting(E_ALL);

$repo = getenv('EPC_REPO') ? rtrim(getenv('EPC_REPO'), '/') : dirname(__DIR__);
$contacts = "$repo/modules/endpoint_configurator/phonesrv/contacts.php";
$scratch = rtrim(sys_get_temp_dir(), '/').'/epc-contacts-'.bin2hex(random_bytes(6));
mkdir("$scratch/html/libs", 0700, TRUE);
mkdir("$scratch/html/configs", 0700, TRUE);
mkdir("$scratch/phonesrv/vendor", 0700, TRUE);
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

// Framework simulado: usuarios "100" (extensión 100), "200" (extensión 300) y
// "400" (sin extensión), todos con contraseña "secret". checkPassword() recibe
// el texto plano; el authenticateUser() eliminado (credencial MD5) marca su
// uso en la salida.
file_put_contents("$scratch/html/libs/misc.lib.php", '<?php
function load_default_timezone() {}
function generarDSNSistema($u, $d, $b = "") { return "fake://$d"; }
function load_language($b = "") {}
function load_language_module($m, $b = "") {}
');
file_put_contents("$scratch/html/configs/default.conf.php", '<?php $arrConf["tlania_dsn"]["acl"] = "fake://acl";');
file_put_contents("$scratch/html/libs/paloSantoDB.class.php", '<?php class paloDB { function __construct($dsn) {} }');
file_put_contents("$scratch/html/libs/paloSantoACL.class.php", '<?php
class paloACL {
    private $users = array("100" => "100", "200" => "300", "400" => NULL);
    function __construct($db) {}
    // Comprobación en texto plano (sin pass-the-hash): se rechaza el MD5 de la contraseña
    function checkPassword($user, $plain) { return array_key_exists($user, $this->users) && $plain === "secret"; }
    function authenticateUser($user, $pass) { echo "LEGACY authenticateUser"; return array_key_exists($user, $this->users) && $pass === md5("secret"); }
    function getUserExtension($user) { return array_key_exists($user, $this->users) ? $this->users[$user] : NULL; }
}
');
file_put_contents("$scratch/phonesrv/vendor/Fake.class.php", '<?php
class Fake {
    function __construct($db, $base) {}
    function handle($id, $path) { echo "SERVE $id ".implode("/", $path); }
}
');

// contacts.php con TLANIA_BASE en el árbol temporal, ejecutado desde phonesrv/
$code = (string)@file_get_contents($contacts);
$patched = str_replace("define('TLANIA_BASE', '/var/www/html/');", "define('TLANIA_BASE', ".var_export("$scratch/html/", TRUE).");", $code);
check('contacts.php found and TLANIA_BASE patched', $code !== '' && $patched !== $code);
file_put_contents("$scratch/phonesrv/contacts.php", $patched);
// Ejecuta contacts.php como lo haría el servidor web (PATH_INFO).
file_put_contents("$scratch/phonesrv/wrap.php", '<?php
$_SERVER["PATH_INFO"] = getenv("PATH_INFO_TEST");
$_SERVER["SERVER_ADDR"] = "127.0.0.1";
require "contacts.php";
');
function contacts($pathInfo)
{
    global $scratch;
    $p = proc_open(array(PHP_BINARY, '-d', 'error_reporting=E_ALL', '-d', 'display_errors=stderr', 'wrap.php'),
        array(0 => array('file', '/dev/null', 'r'), 1 => array('pipe', 'w'), 2 => array('pipe', 'w')),
        $pipes, "$scratch/phonesrv", array('PATH_INFO_TEST' => $pathInfo));
    $out = stream_get_contents($pipes[1]);
    $err = stream_get_contents($pipes[2]);
    fclose($pipes[1]);
    fclose($pipes[2]);
    proc_close($p);
    return array($out, $err);
}

list($out, $err) = contacts('/Fake/100:secret/directory');
check('user 100 owning extension 100 gets the directory of exten100',
    strpos($out, 'SERVE exten100 directory') !== FALSE, trim($out.$err));
check('no PHP messages', $err === '', $err);
check('authenticates through paloACL::checkPassword with the plaintext (no authenticateUser)',
    strpos($out, 'LEGACY') === FALSE, trim($out));

foreach (array(
    array('/Fake/200:secret/directory', 'user 200 whose extension is 300'),
    array('/Fake/400:secret/directory', 'user 400 without an extension'),
    array('/Fake/100:wrong/directory', 'wrong password'),
    array('/Fake/999:secret/directory', 'unknown user'),
    array('/Fake/100:'.md5('secret').'/directory', 'MD5 of the password as the password (pass-the-hash)'),
    ) as $case) {
    list($out, $err) = contacts($case[0]);
    check("refused: $case[1] (403, nothing served)",
        strpos($out, 'SERVE') === FALSE && strpos($out, 'Invalid hash') !== FALSE, trim($out.$err));
}

echo ($failures == 0) ? "ALL PASS\n" : "$failures FAILURE(S)\n";
exit($failures == 0 ? 0 : 1);
