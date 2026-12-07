<?php

// Runs the production HTTP adapter against a real analyzer, without database writes.
use App\Services\AuditService;
use Illuminate\Contracts\Console\Kernel;
use Illuminate\Http\UploadedFile;

$root = dirname(__DIR__, 2).'/backend-laravel/backend-laravel';
require $root.'/vendor/autoload.php';
$app = require $root.'/bootstrap/app.php';
$app->make(Kernel::class)->bootstrap();
config([
    'services.python_api.url' => $argv[2],
    'services.python_api.token' => $argv[3],
    'services.python_api.connect_timeout' => 2,
    'services.python_api.timeout' => 20,
]);

try {
    $file = new UploadedFile($argv[1], basename($argv[1]), 'application/pdf', null, true);
    $result = app(AuditService::class)->analyze($file, $argv[4] !== '' ? $argv[4] : null);
    echo json_encode(['ok' => true, 'analysis' => $result], JSON_UNESCAPED_UNICODE | JSON_THROW_ON_ERROR);
} catch (RuntimeException $error) {
    echo json_encode(['ok' => false, 'error' => $error->getMessage()], JSON_UNESCAPED_UNICODE | JSON_THROW_ON_ERROR);
}
