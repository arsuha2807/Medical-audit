<?php

use Illuminate\Foundation\Application;
use Illuminate\Foundation\Bootstrap\LoadConfiguration;
use Illuminate\Foundation\Configuration\Exceptions;
use Illuminate\Foundation\Configuration\Middleware;

$app = Application::configure(basePath: dirname(__DIR__))
    ->withRouting(
        web: __DIR__.'/../routes/web.php',
        commands: __DIR__.'/../routes/console.php',
        health: '/up',
    )
    ->withMiddleware(function (Middleware $middleware): void {
        //
    })
    ->withExceptions(function (Exceptions $exceptions): void {
        //
    })->create();

$app->afterBootstrapping(LoadConfiguration::class, static function (Application $app): void {
    if ($app->configurationIsCached()) {
        return;
    }

    // Laravel merges its default database, cache and queue drivers into project config.
    foreach (['database', 'cache', 'queue'] as $name) {
        $app['config']->set($name, require $app->configPath($name.'.php'));
    }
});

return $app;
