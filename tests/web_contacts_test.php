<?php
/*
 * phonesrv/contacts.php: the AUTHTOKEN is EXTENSION:PASSWORD of the Issabel
 * user that owns the extension. The user named EXTENSION must authenticate
 * AND have that extension assigned (acl_user.extension) before the
 * directory of "extenEXTENSION" is served.
 *
 * contacts.php runs in a child PHP process with ISSABEL_BASE pointed at a
 * scratch directory holding fake framework libraries (paloACL answers from a
 * fixture) and a fake vendor class that prints what it was asked to serve.
 *
 * Usage: php tests/web_contacts_test.php
 *        EPC_REPO=<other checkout> php tests/web_contacts_test.php
 * Prints one PASS/FAIL line per assertion; exits 1 when any assertion fails.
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

// Fake framework: users "100" (extension 100), "200" (extension 300) and
// "400" (no extension), all with password "secret". checkPassword() takes
// the plaintext; the removed authenticateUser() (MD5 credential) marks its
// use in the output.
file_put_contents("$scratch/html/libs/misc.lib.php", '<?php
function load_default_timezone() {}
function generarDSNSistema($u, $d, $b = "") { return "fake://$d"; }
');
file_put_contents("$scratch/html/configs/default.conf.php", '<?php $arrConf["issabel_dsn"]["acl"] = "fake://acl";');
file_put_contents("$scratch/html/libs/paloSantoDB.class.php", '<?php class paloDB { function __construct($dsn) {} }');
file_put_contents("$scratch/html/libs/paloSantoACL.class.php", '<?php
class paloACL {
    private $users = array("100" => "100", "200" => "300", "400" => NULL);
    function __construct($db) {}
    // Plaintext check (no pass-the-hash): the MD5 of the password is refused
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

// contacts.php with ISSABEL_BASE in the scratch tree, run from phonesrv/
$code = (string)@file_get_contents($contacts);
$patched = str_replace("define('ISSABEL_BASE', '/var/www/html/');", "define('ISSABEL_BASE', ".var_export("$scratch/html/", TRUE).");", $code);
check('contacts.php found and ISSABEL_BASE patched', $code !== '' && $patched !== $code);
file_put_contents("$scratch/phonesrv/contacts.php", $patched);
// Run contacts.php as the web server would (PATH_INFO).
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
