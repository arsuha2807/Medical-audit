<?php

use App\Models\User;
use Illuminate\Support\Facades\Artisan;

Artisan::command('medaudit:admin {email}', function () {
    $user = User::where('email', $this->argument('email'))->firstOrFail();
    if (! $this->confirm('Назначить этому пользователю роль администратора без доступа к эпикризам?')) {
        return 1;
    }
    $user->update(['role' => 'admin']);
    $this->info('Роль обновлена.');
});
