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
 * Spanish coverage of the endpoint configurator (Tlania 0.1.0 alpha targets Spanish-speaking
 * users). Every literal string that its files pass to _tr() must have a non-empty Spanish entry
 * in the catalogs that load_language_module() merges for them: the module's lang/es.lang (plus
 * the dialog's own lang/es.lang for dialogs/<name>/) over the framework catalog lang/es.lang.
 * The translation keeps the printf conversions of the key, in the same order. PHP comments are
 * ignored (examples in docblocks are not shown to anybody). phonesrv/ (the XML service the
 * phones browse) does not load any catalog yet; its strings are checked so the module catalog is
 * ready when it does.
 *
 * The framework catalog is looked up in this repository, in the sibling clone ../tlania-framework
 * and in the installed /var/www/html/lang/es.lang; when none exists, a string missing from the
 * page's own catalogs is reported as SKIP instead of FAIL.
 *
 * Usage: php tests/lang_es_coverage_test.php   (exit 1 on any FAIL)
 */
error_reporting(E_ALL);

/* scan: file, directory or glob of the page (relative to the repository);
   catalogs: directories whose lang/es.lang the page loads, most specific first;
   exclude: path prefixes not scanned (other pages, vendored code) */
$PAGES = array(
    array('scan' => 'modules/endpoint_configurator', 'catalogs' => array('{SCAN}'),
          'exclude' => array('modules/endpoint_configurator/dialogs')),
    array('scan' => 'modules/endpoint_configurator/dialogs/*/',
          'catalogs' => array('{SCAN}', 'modules/endpoint_configurator')),
);

$fails = 0; $skips = 0; $checked = 0;
function check($name, $ok, $detail = '')
{
    global $fails;
    if (!$ok) {
        echo "FAIL: $name".($detail === '' ? '' : " -- $detail")."\n";
        $fails++;
    }
}

$top = dirname(__DIR__);

/* key => translation of a lang/*.lang file ($arrLang or $arrLangModule) */
function lang_entries($file)
{
    if (!is_file($file)) return array();
    unset($GLOBALS['arrLang'], $GLOBALS['arrLangModule']);
    $arrLang = $arrLangModule = NULL;
    include $file;
    $out = array();
    foreach (array($GLOBALS['arrLang'] ?? NULL, $GLOBALS['arrLangModule'] ?? NULL, $arrLang, $arrLangModule) as $a) {
        if (is_array($a)) $out = $a + $out;
    }
    unset($GLOBALS['arrLang'], $GLOBALS['arrLangModule']);
    return $out;
}

function strip_php_comments($src)
{
    $out = '';
    foreach (token_get_all($src) as $t) {
        if (is_array($t)) {
            if ($t[0] === T_COMMENT || $t[0] === T_DOC_COMMENT) continue;
            $out .= $t[1];
        } else {
            $out .= $t;
        }
    }
    return $out;
}

/* literal first arguments of _tr('...') / _tr("...") (no interpolation) */
function tr_literals($src)
{
    preg_match_all('/(?<![A-Za-z0-9_>:$\\\\])_tr\(\s*(\'(?:[^\'\\\\]|\\\\.)*\'|"(?:[^"\\\\$]|\\\\.)*")\s*[\),]/', $src, $m);
    $ids = array();
    foreach ($m[1] as $lit) {
        $ids[] = $lit[0] === "'" ? str_replace(array("\\'", '\\\\'), array("'", '\\'), substr($lit, 1, -1))
            : stripcslashes(substr($lit, 1, -1));
    }
    return $ids;
}

function conversions($s)
{
    preg_match_all('/%(?:\d+\$)?[-+ 0]*\d*(?:\.\d+)?[bcdeEfFgGosuxX%]/', $s, $m);
    return array_values(array_filter($m[0], function ($c) { return $c !== '%%'; }));
}

function page_files($path, $exclude)
{
    $files = array();
    $roots = is_file($path) ? array($path) : array();
    if (is_dir($path)) {
        $it = new RecursiveIteratorIterator(new RecursiveDirectoryIterator($path, FilesystemIterator::SKIP_DOTS));
        foreach ($it as $f) $roots[] = $f->getPathname();
    }
    foreach ($roots as $f) {
        if (!preg_match('/\.(php|tpl|module)$/', $f)) continue;
        foreach ($exclude as $x) if (strpos($f, $x) === 0) continue 2;
        $files[] = $f;
    }
    sort($files);
    return $files;
}

$fwCatalog = NULL;
foreach (array("$top/framework/html/lang/es.lang", dirname($top).'/tlania-framework/framework/html/lang/es.lang',
               '/var/www/html/lang/es.lang') as $c) {
    if (is_file($c)) { $fwCatalog = $c; break; }
}
$global = $fwCatalog === NULL ? array() : lang_entries($fwCatalog);
echo $fwCatalog === NULL ? "NOTE: framework catalog lang/es.lang not found\n" : "NOTE: framework catalog $fwCatalog\n";

foreach ($PAGES as $page) {
    $scans = glob("$top/{$page['scan']}", GLOB_BRACE);
    if (!$scans) { check("page exists: {$page['scan']}", FALSE); continue; }
    $exclude = array();
    foreach ($page['exclude'] ?? array() as $x) foreach (glob("$top/$x", GLOB_BRACE) ?: array() as $g) $exclude[] = $g;
    foreach ($scans as $scan) {
        $rel = rtrim(substr($scan, strlen($top) + 1), '/');
        $own = array();
        $catalogs = $page['catalogs'];
        if (!$catalogs) $catalogs = array($rel);
        foreach ($catalogs as $cdir) {
            $cdir = str_replace('{SCAN}', $rel, $cdir);
            $own += lang_entries("$top/$cdir/lang/es.lang");
        }
        $ids = array();
        $files = page_files($scan, $exclude);
        check("page $rel has PHP or template files", count($files) > 0);
        foreach ($files as $f) {
            $src = file_get_contents($f);
            if (preg_match('/\.(php|module)$/', $f)) $src = strip_php_comments($src);
            foreach (tr_literals($src) as $id) $ids[$id] = substr($f, strlen($top) + 1);
        }
        foreach ($ids as $id => $file) {
            $checked++;
            $short = strlen($id) > 70 ? substr($id, 0, 67).'...' : $id;
            if (isset($own[$id]) && $own[$id] !== '') {
                $tr = $own[$id];
            } elseif (isset($global[$id]) && $global[$id] !== '') {
                $tr = $global[$id];
            } elseif ($fwCatalog === NULL) {
                echo "SKIP: $rel: '$short' ($file) is not in the page catalog; framework catalog unavailable\n";
                $skips++;
                continue;
            } else {
                check("$rel: Spanish entry for '$short'", FALSE, $file);
                continue;
            }
            check("$rel: same printf conversions for '$short'", conversions($id) === conversions($tr),
                implode(' ', conversions($id)).' vs '.implode(' ', conversions($tr)));
        }
    }
}

echo "$checked strings checked, $skips skipped, $fails failed\n";
echo $fails ? "FAILED\n" : "PASS\n";
exit($fails ? 1 : 0);
