<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\DB;
use Illuminate\Support\Facades\Schema;

return new class extends Migration {
    public function up(): void
    {
        Schema::table('users', fn (Blueprint $table) => $table->softDeletes());
        Schema::table('episodes', function (Blueprint $table) {
            $table->softDeletes();
            $table->unsignedBigInteger('file_size')->nullable();
            $table->string('file_sha256', 64)->nullable();
            $table->string('requested_diagnosis', 10)->nullable();
            $table->index(['user_id', 'created_at']);
            $table->index(['diagnosis_code', 'created_at']);
        });
        DB::statement('ALTER TABLE episodes DROP CONSTRAINT episodes_user_id_foreign');
        DB::statement('ALTER TABLE episodes ADD CONSTRAINT episodes_user_id_foreign FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE RESTRICT');
        foreach (['extracted_facts', 'check_results', 'analysis_warnings'] as $column) {
            DB::statement("ALTER TABLE episodes ALTER COLUMN $column TYPE jsonb USING $column::jsonb");
        }
    }

    public function down(): void
    {
        throw new RuntimeException('Restore a backup instead of removing document retention metadata.');
    }
};
