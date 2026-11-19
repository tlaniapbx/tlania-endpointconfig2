<?php
/*
 * Regression test for the endpoint_configurator event streams (scanStatus,
 * configStatus) on PHP 8.5.
 *
 * Covered:
 *  - paloServerSentEvents::handle() takes the client state (progress log,
 *    scan socket, endpoint list) only from the session: a "clientstate" sent
 *    by the request is never used, a missing or wrong hash is a mismatch.
 *  - paloEndpointConfigStatus opens and removes only a progress log created
 *    by the module in its private directory; any other path is neither read
 *    nor unlinked.
 *  - paloEndpointScanStatus connects only to a detect_endpoints socket at
 *    /run/detect_endpoints-XXXXXXXX/scan.sock.
 *  - No PHP warnings, notices or deprecations (E_ALL).
 *
 * paloDB, the framework helpers and Services_JSON are replaced by small fakes
 * (Services_JSON comes from the framework checkout next to this repository
 * when present). No Issabel, Asterisk or database installation is needed.
 *
 * Usage: php tests/web_sse_test.php
 *        EPC_REPO=<other checkout> php tests/web_sse_test.php   (test another tree)
 * Prints one PASS/FAIL line per assertion; exits 1 when any assertion fails.
 * The test re-runs itself with sys_temp_dir pointing to a fresh scratch
 * directory under the system temp dir, removed at exit.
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
    // header() after the test output started: CLI artifact, not a module defect
    if (strpos($errstr, 'Cannot modify header information') === 0) return true;
    $GLOBALS['php_messages'][] = "$errstr at ".basename($errfile).":$errline";
    return true;
});

$repo = getenv('EPC_REPO') ? rtrim(getenv('EPC_REPO'), '/') : dirname(__DIR__);
$module = "$repo/modules/endpoint_configurator";
$framework = dirname(dirname(__DIR__)).'/framework/framework/html';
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

/* ----------------------------------------------------------------- fakes */

// Framework stand-ins, found through include_path as libs/*.php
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

// Implementation that records the state handle() gives it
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

    // Even with a valid hash, a clientstate parameter is ignored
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
    // A file outside the module private directory must be neither read nor removed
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

    // The module's own log is read and removed at the end
    $own = endpointconfigNewConfigLog();
    check('own progress log created in the private directory',
        is_string($own) && strpos($own, "$scratch/issabel-endpointconfig/endpointconfig-") === 0, (string)$own);
    check('private directory is 0700', (fileperms("$scratch/issabel-endpointconfig") & 0777) == 0700);
    file_put_contents($own, "2024-01-01 00:00:00 : INFO: END ENDPOINT CONFIGURATION\n");
    $state = array('endpoints' => array(), 'configLog' => $own, 'logOffset' => 0);
    $resp = array();
    $mon = new paloEndpointConfigStatus();
    $mon->findInitialStateDifferences($state, $resp);
    check('own progress log consumed and removed', !file_exists($own) && is_null($state['configLog']));
    check('quit reported', isset($resp['endpointchanges'][0][0]) && $resp['endpointchanges'][0][0] == 'quit');

    check('path validator: traversal refused',
        !endpointconfigIsConfigLogPath("$scratch/issabel-endpointconfig/../victim.log"));
    check('path validator: trailing newline refused',
        !endpointconfigIsConfigLogPath("$scratch/issabel-endpointconfig/endpointconfig-abcdef\n"));
});

section('finished configuration without a progress stream', function () use ($scratch) {
    /* The "configuration in progress" state was cleared only by the browser's
     * progress stream: with the page closed, every later scan or configuration
     * failed with "There is an endpoint configuration in progress" until
     * logout (found on a real server). */
    check('endpointconfigActiveConfigLog exists', function_exists('endpointconfigActiveConfigLog'));
    if (!function_exists('endpointconfigActiveConfigLog')) return;
    $m = 'endpoint_configurator';
    $saved = array();
    $save = function ($s) use (&$saved) { $saved[] = $s; };

    $log = endpointconfigNewConfigLog();
    file_put_contents($log, "2026-11-19 10:44:26 : INFO: (issabel-endpointconfig) BEGIN ENDPOINT CONFIGURATION\n");
    $_SESSION[$m] = array('estadoCliente' => array('configLog' => $log, 'logOffset' => 0));
    check('running configuration stays in progress', endpointconfigActiveConfigLog($m, $save) === $log && is_file($log) && !$saved);

    file_put_contents($log, "2026-11-19 10:44:27 : INFO: (issabel-endpointconfig) END ENDPOINT CONFIGURATION\n", FILE_APPEND);
    check('finished configuration is no longer in progress', is_null(endpointconfigActiveConfigLog($m, $save)));
    check('finished configuration: state cleared, log saved once and removed',
        is_null(endpointconfigSessionState($m, 'configLog')) && count($saved) == 1
        && strpos($saved[0], 'END ENDPOINT CONFIGURATION') !== FALSE && !file_exists($log), json_encode($saved));

    $_SESSION[$m]['estadoCliente']['configLog'] = "$scratch/issabel-endpointconfig/endpointconfig-gone99";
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
