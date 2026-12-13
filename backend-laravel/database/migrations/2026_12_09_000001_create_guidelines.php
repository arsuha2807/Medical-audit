<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\Schema;

return new class extends Migration {
    public function up(): void
    {
        Schema::create('clinical_guidelines', function (Blueprint $table) {
            $table->id();
            $table->string('source_id', 32);
            $table->string('sha256', 64);
            $table->text('title');
            $table->jsonb('icd_codes');
            $table->string('age_group')->nullable();
            $table->unsignedSmallInteger('approval_year')->nullable();
            $table->string('source_url');
            $table->string('pdf_path');
            $table->jsonb('examples');
            $table->jsonb('draft_rules');
            $table->timestamp('imported_at');
            $table->unique(['source_id', 'sha256']);
        });
        Schema::create('clinical_rule_sets', function (Blueprint $table) {
            $table->id();
            $table->string('version', 16)->unique();
            $table->jsonb('rules');
            $table->string('reviewed_by');
            $table->timestamp('published_at');
        });
    }
    public function down(): void
    {
        Schema::dropIfExists('clinical_rule_sets');
        Schema::dropIfExists('clinical_guidelines');
    }
};
