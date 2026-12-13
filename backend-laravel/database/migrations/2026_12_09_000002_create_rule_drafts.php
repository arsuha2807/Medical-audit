<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\Schema;

return new class extends Migration {
    public function up(): void
    {
        Schema::create('clinical_rule_drafts', function (Blueprint $table) {
            $table->id();
            $table->foreignId('guideline_id')->constrained('clinical_guidelines')->restrictOnDelete();
            $table->string('icd_code', 10);
            $table->string('model');
            $table->jsonb('rules');
            $table->unsignedInteger('page_start');
            $table->unsignedInteger('page_end');
            $table->unsignedInteger('request_count');
            $table->boolean('range_complete');
            $table->timestamp('created_at');
        });
    }
    public function down(): void
    {
        Schema::dropIfExists('clinical_rule_drafts');
    }
};
