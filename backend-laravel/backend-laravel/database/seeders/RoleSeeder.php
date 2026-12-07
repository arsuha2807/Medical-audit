<?php

namespace Database\Seeders;

use App\Models\User;
use Illuminate\Database\Seeder;
use Illuminate\Support\Facades\Hash;
use RuntimeException;

class RoleSeeder extends Seeder
{
    public function run(): void
    {
        if (! app()->environment('local', 'testing')) {
            throw new RuntimeException('Демонстрационные пользователи доступны только локально.');
        }
        $password = env('DEMO_USER_PASSWORD');
        if (! is_string($password) || strlen($password) < 12) {
            throw new RuntimeException('Укажите DEMO_USER_PASSWORD длиной не менее 12 символов.');
        }
        foreach (['chief' => 'Главный врач', 'doctor' => 'Иванов Иван'] as $role => $name) {
            User::updateOrCreate(['email' => $role.'@hospital.ru'], [
                'name' => $name, 'password' => Hash::make($password), 'role' => $role,
            ]);
        }
    }
}
