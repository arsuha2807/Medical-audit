<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\Schema;

return new class extends Migration {
    public function up(): void
    {
        Schema::table('knowledge_sync_runs', function (Blueprint $table) {
            $table->string('diagnosis_code', 10)->nullable();
        });
    }

    public function down(): void
    {
        Schema::table('knowledge_sync_runs', function (Blueprint $table) {
            $table->dropColumn('diagnosis_code');
        });
    }
};
