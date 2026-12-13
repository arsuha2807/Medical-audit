<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\Schema;

return new class extends Migration {
    public function up(): void
    {
        Schema::table('clinical_guidelines', function (Blueprint $table) {
            $table->jsonb('automatic_rules')->nullable();
            $table->string('compiler_version', 32)->nullable();
        });
    }

    public function down(): void
    {
        throw new RuntimeException('Restore a backup to preserve automatic rule provenance.');
    }
};
