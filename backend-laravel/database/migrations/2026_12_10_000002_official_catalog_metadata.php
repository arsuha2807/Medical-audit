<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\Schema;

return new class extends Migration {
    public function up(): void
    {
        Schema::table('clinical_guidelines', function (Blueprint $table) {
            $table->jsonb('official_metadata')->nullable();
            $table->timestamp('catalog_checked_at')->nullable();
        });
    }

    public function down(): void
    {
        Schema::table('clinical_guidelines', function (Blueprint $table) {
            $table->dropColumn(['official_metadata', 'catalog_checked_at']);
        });
    }
};
