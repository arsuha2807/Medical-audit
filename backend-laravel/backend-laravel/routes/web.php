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
});

Route::middleware('auth')->group(function () {
    Route::get('/dashboard', fn () => redirect()->route(Auth::user()->isChief() ? 'dashboard.chief' : 'dashboard.doctor'))->name('dashboard');
    Route::get('/dashboard/chief', [EpisodeController::class, 'chiefIndex'])->name('dashboard.chief');
    Route::get('/dashboard/doctor', [EpisodeController::class, 'doctorIndex'])->name('dashboard.doctor');
    Route::post('/episodes', [EpisodeController::class, 'store'])->middleware('throttle:20,1')->name('episodes.store');
    Route::get('/episodes/{episode}/download', [EpisodeController::class, 'download'])->name('episodes.download');
    Route::get('/episodes/{episode}/export', [EpisodeController::class, 'export'])->name('episodes.export');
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
