<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\Schema;

return new class extends Migration {
    public function up(): void
    {
        Schema::table('clinical_guidelines', function (Blueprint $table) {
            $table->string('source_status', 20)->default('unverified');
            $table->timestamp('source_checked_at')->nullable();
            $table->unsignedBigInteger('source_checked_by')->nullable();
        });
        Schema::create('knowledge_publications', function (Blueprint $table) {
            $table->id();
            $table->foreignId('guideline_id')->constrained('clinical_guidelines')->restrictOnDelete();
            $table->unsignedBigInteger('reviewed_by');
            $table->string('source_id', 32);
            $table->boolean('adult_scope_confirmed');
            $table->jsonb('rules');
            $table->string('status', 20)->default('pending');
            $table->string('version', 16)->nullable();
            $table->string('failure_reason', 500)->nullable();
            $table->timestamp('created_at');
            $table->timestamp('finished_at')->nullable();
            $table->index(['status','id']);
        });
        Schema::create('knowledge_sync_runs', function (Blueprint $table) {
            $table->id();
            $table->string('mode', 20);
            $table->jsonb('source_ids')->nullable();
            $table->string('status', 20)->default('pending');
            $table->unsignedBigInteger('requested_by')->nullable();
            $table->string('schedule_key', 20)->nullable()->unique();
            $table->jsonb('result')->nullable();
            $table->string('failure_reason', 500)->nullable();
            $table->timestamp('created_at');
            $table->timestamp('started_at')->nullable();
            $table->timestamp('finished_at')->nullable();
            $table->index(['status','id']);
        });
    }
    public function down(): void
    {
        throw new RuntimeException('Restore a backup to preserve knowledge synchronization history.');
    }
};
