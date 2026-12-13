<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Support\Facades\DB;

return new class extends Migration {
    public function up(): void
    {
        DB::statement('ALTER TABLE users DROP CONSTRAINT IF EXISTS users_role_check');
        DB::statement("ALTER TABLE users ADD CONSTRAINT users_role_check CHECK (role IN ('doctor', 'chief', 'admin'))");
    }

    public function down(): void
    {
        throw new RuntimeException('Restore a backup to roll back roles safely.');
    }
};
