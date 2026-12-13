<?php

use App\Http\Controllers\Admin\UserController;
use App\Http\Controllers\EpisodeController;
use App\Http\Controllers\ProfileController;
use Illuminate\Support\Facades\Auth;
use Illuminate\Support\Facades\DB;
use Illuminate\Support\Facades\Route;

Route::get('/', fn () => Auth::check() ? redirect()->route('dashboard') : view('auth.login'));
Route::get('/health', function () {
    try {
        DB::select('SELECT 1');
        return response()->json(['status' => 'ok']);
    } catch (Throwable) {
        return response()->json(['status' => 'unavailable'], 503);
    }
})->withoutMiddleware('web');

Route::middleware('auth')->group(function () {
    Route::get('/knowledge', [\App\Http\Controllers\KnowledgeController::class, 'index'])->name('knowledge.index');
    Route::post('/knowledge/sync', [\App\Http\Controllers\KnowledgeController::class, 'sync'])->middleware('throttle:10,1')->name('knowledge.sync');
    Route::post('/guidelines/{id}/publish', [\App\Http\Controllers\KnowledgeController::class, 'publish'])->whereNumber('id')->middleware('throttle:10,1')->name('guidelines.publish');
    Route::patch('/guidelines/{id}/source-status', [\App\Http\Controllers\KnowledgeController::class, 'sourceStatus'])->whereNumber('id')->name('guidelines.source-status');
    Route::get('/guidelines', [\App\Http\Controllers\GuidelineController::class, 'index'])->name('guidelines.index');
    Route::get('/guidelines/{id}/pdf', [\App\Http\Controllers\GuidelineController::class, 'pdf'])->whereNumber('id')->name('guidelines.pdf');
    Route::get('/guidelines/{id}/attributes.json', [\App\Http\Controllers\GuidelineController::class, 'attributes'])->whereNumber('id')->name('guidelines.attributes');
    Route::get('/guidelines/{id}', [\App\Http\Controllers\GuidelineController::class, 'show'])->whereNumber('id')->name('guidelines.show');
    Route::get('/dashboard', fn () => redirect()->route(Auth::user()->isAdmin() ? 'admin.users.index' : (Auth::user()->isChief() ? 'dashboard.chief' : 'dashboard.doctor')))->name('dashboard');
    Route::get('/dashboard/chief', [EpisodeController::class, 'chiefIndex'])->name('dashboard.chief');
    Route::get('/dashboard/doctor', [EpisodeController::class, 'doctorIndex'])->name('dashboard.doctor');
    Route::post('/episodes', [EpisodeController::class, 'store'])->middleware('throttle:20,1')->name('episodes.store');
    Route::post('/episodes/{episode}/retry', [EpisodeController::class, 'retry'])->name('episodes.retry');
    Route::get('/episodes/statuses', [EpisodeController::class, 'statuses'])->name('episodes.statuses');
    Route::get('/episodes/{episode}/status', [EpisodeController::class, 'status'])->name('episodes.status');
    Route::get('/episodes/{episode}/download', [EpisodeController::class, 'download'])->name('episodes.download');
    Route::get('/episodes/{episode}/export', [EpisodeController::class, 'export'])->name('episodes.export');
    Route::get('/episodes/{episode}/runs/{run}/page/{page}', [EpisodeController::class, 'pageImage'])->whereNumber(['run', 'page'])->middleware('throttle:60,1')->name('episodes.page');
    Route::get('/episodes/{episode}', [EpisodeController::class, 'show'])->name('episodes.show');
    Route::delete('/episodes/{episode}', [EpisodeController::class, 'destroy'])->name('episodes.destroy');

    Route::get('/profile', [ProfileController::class, 'edit'])->name('profile.edit');
    Route::patch('/profile', [ProfileController::class, 'update'])->name('profile.update');
    Route::delete('/profile', [ProfileController::class, 'destroy'])->name('profile.destroy');

    Route::prefix('admin')->group(function () {
        Route::get('/users', [UserController::class, 'index'])->name('admin.users.index');
        Route::patch('/users/{user}/role', [UserController::class, 'updateRole'])->name('admin.users.updateRole');
        Route::delete('/users/{user}', [UserController::class, 'destroy'])->name('admin.users.destroy');
    });
});

require __DIR__.'/auth.php';
