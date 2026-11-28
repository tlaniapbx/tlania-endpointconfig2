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
 * modules/endpoint_configurator/configs/default.conf.php: tftpboot_path is the platform
 * layer's dir.tftp_root (Phase 14, T14.5), read through the framework's web stub
 * libs/TlaniaPlatform.class.php, never an EL literal.
 *
 * The configuration is included the way index.php includes it (current directory = the
 * document root), from a temporary document root whose libs/TlaniaPlatform.class.php loads the
 * class of the sibling checkout ../tlania-config_helpers (Sandbox pattern). The other module
 * settings keep their values.
 *
 * Uso: php tests/platform_config_test.php
 *        EPC_REPO=<otra copia> php tests/platform_config_test.php
 * Imprime una línea PASS/FAIL por aserción; termina con 1 cuando alguna aserción falla.
 */
error_reporting(E_ALL);

$repo = getenv('EPC_REPO') ? rtrim(getenv('EPC_REPO'), '/') : dirname(__DIR__);
$layer = dirname($repo).'/tlania-config_helpers';
$class = "$layer/platform/TlaniaPlatform.class.php";
$debian = "$layer/platform/platform.d/debian13.conf";
$el10 = "$layer/tests/fixtures/platform.d/test-el10.conf";
$config = "$repo/modules/endpoint_configurator/configs/default.conf.php";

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

if (!is_file($class) || !is_file($debian) || !is_file($el10)) {
    echo "FAIL: platform layer found in the sibling checkout ../tlania-config_helpers ".
        "(missing $layer: clone tlania-config_helpers next to tlania-endpointconfig2, branch debian13)\n";
    exit(1);
}

$scratch = rtrim(sys_get_temp_dir(), '/').'/epc-platform-'.bin2hex(random_bytes(6));
mkdir("$scratch/html/libs", 0700, TRUE);
register_shutdown_function(function () use ($scratch) { exec('rm -rf '.escapeshellarg($scratch)); });
// the framework's one-line web stub, pointing at the sibling class instead of /usr/share/tlania
file_put_contents("$scratch/html/libs/TlaniaPlatform.class.php",
    '<?php require_once '.var_export($class, TRUE).';');
// copies owned by whoever runs the test (as root the class refuses a file root does not own)
copy($debian, "$scratch/debian13.conf");
copy($el10, "$scratch/test-el10.conf");
chmod("$scratch/debian13.conf", 0644);
chmod("$scratch/test-el10.conf", 0644);

function load_config($file, array $platform)
{
    global $arrConfModule;
    $arrConfModule = array();
    $GLOBALS['TLANIA_PLATFORM'] = $platform;
    include $file;
    unset($GLOBALS['TLANIA_PLATFORM']);
    return $arrConfModule;
}

chdir("$scratch/html");
$cwd = getcwd();
check('the configuration exists', is_file($config));
$src = (string)file_get_contents($config);
check('no EL literal /tftpboot', strpos($src, '/tftpboot') === FALSE);
check('loads the class through the web stub libs/TlaniaPlatform.class.php',
    preg_match("~^require_once 'libs/TlaniaPlatform\\.class\\.php';$~m", $src) === 1);

// the data file of the layer (non-root: TLANIA_PLATFORM_FILE selects the copy)
$GLOBALS['TLANIA_PLATFORM_FILE'] = "$scratch/debian13.conf";
$c = load_config($config, array());
check('Debian data file: tftpboot_path = /srv/tftp', ($c['tftpboot_path'] ?? NULL) === '/srv/tftp',
    var_export($c['tftpboot_path'] ?? NULL, TRUE));
check('other settings unchanged', ($c['module_name'] ?? NULL) === 'endpoint_configurator'
    && ($c['templates_dir'] ?? NULL) === 'themes');

// the EL10 fixture gives the EL value: the value comes from the data, not from the code
$GLOBALS['TLANIA_PLATFORM_FILE'] = "$scratch/test-el10.conf";
$c = load_config($config, array());
check('EL10 fixture: tftpboot_path = /tftpboot', ($c['tftpboot_path'] ?? NULL) === '/tftpboot',
    var_export($c['tftpboot_path'] ?? NULL, TRUE));

// in-process override of the key wins (the tests' injection rule of the layer)
$c = load_config($config, array('dir.tftp_root' => '/srv/elsewhere'));
check('override dir.tftp_root wins', ($c['tftpboot_path'] ?? NULL) === '/srv/elsewhere');

// a missing key is an error, not a silent literal
$GLOBALS['TLANIA_PLATFORM_FILE'] = "$scratch/absent.conf";
$err = NULL;
try {
    load_config($config, array());
} catch (RuntimeException $e) {
    $err = $e->getMessage();
}
check('unreadable layer: RuntimeException naming dir.tftp_root',
    !is_null($err) && strpos($err, 'dir.tftp_root') !== FALSE, (string)$err);
check('included from the document root', $cwd === getcwd());

echo $failures ? "\n$failures FAILED\n" : "\nALL PASS\n";
exit($failures ? 1 : 0);
