<?php

namespace Database\Seeders;

use App\Models\User;
use Illuminate\Database\Seeder;
use Illuminate\Support\Facades\DB;
use RuntimeException;

class RoleSeeder extends Seeder
{
    public function run(): void
    {
        DB::transaction(function () {
            DB::statement('LOCK TABLE users IN SHARE ROW EXCLUSIVE MODE');
            if (User::withTrashed()->exists()) {
                return;
            }

            $roles = ['doctor' => 'Врач', 'chief' => 'Главный врач', 'admin' => 'Администратор'];
            foreach ($roles as $role => $name) {
                $key = 'INITIAL_'.strtoupper($role).'_PASSWORD';
                $password = env($key);
                if (!is_string($password) || strlen($password) < 16) {
                    throw new RuntimeException("Set $key to at least 16 characters for first deployment.");
                }
                User::create([
                    'email' => $role.'@hospital.ru',
                    'name' => $name,
                    'role' => $role,
                    'password' => $password,
                ]);
            }
        });
    }
}
