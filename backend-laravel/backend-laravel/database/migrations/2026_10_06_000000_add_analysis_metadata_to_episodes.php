<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\Schema;

return new class extends Migration
{
    public function up(): void
    {
        Schema::table('episodes', function (Blueprint $table) {
            $table->uuid('analysis_id')->nullable();
            $table->string('rules_version', 64)->nullable();
            $table->json('analysis_warnings')->nullable();
            $table->boolean('requires_review')->default(true);
            $table->string('failure_reason', 500)->nullable();
        });
    }

    public function down(): void
    {
        Schema::table('episodes', function (Blueprint $table) {
            $table->dropColumn(['analysis_id', 'rules_version', 'analysis_warnings', 'requires_review', 'failure_reason']);
        });
    }
};
