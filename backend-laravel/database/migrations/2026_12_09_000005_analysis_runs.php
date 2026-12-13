<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\DB;
use Illuminate\Support\Facades\Schema;

return new class extends Migration {
    public function up(): void
    {
        Schema::create('analysis_runs', function (Blueprint $table) {
            $table->id();
            $table->foreignId('episode_id')->constrained()->restrictOnDelete();
            $table->string('status', 20);
            $table->string('requested_diagnosis', 10)->nullable();
            $table->string('rules_version', 64)->nullable();
            $table->jsonb('result')->nullable();
            $table->string('failure_reason', 500)->nullable();
            $table->timestamps();
            $table->index(['episode_id', 'id']);
        });
        DB::table('episodes')->where('status', 'pending')->update([
            'status' => 'failed', 'failure_reason' => 'Задание предыдущей версии прервано при обновлении.',
        ]);
        DB::table('episodes')->orderBy('id')->chunkById(100, function ($episodes) {
            foreach ($episodes as $episode) {
                DB::table('analysis_runs')->insert([
                    'episode_id' => $episode->id, 'status' => $episode->status,
                    'requested_diagnosis' => $episode->requested_diagnosis,
                    'rules_version' => $episode->rules_version,
                    'result' => $episode->status === 'completed' ? json_encode([
                        'analysis_id' => $episode->analysis_id, 'diagnosis' => $episode->diagnosis_code,
                        'quality_score' => $episode->quality_score,
                        'extracted_facts' => json_decode($episode->extracted_facts ?? 'null'),
                        'results' => json_decode($episode->check_results ?? 'null'),
                        'warnings' => json_decode($episode->analysis_warnings ?? 'null'),
                        'rules_version' => $episode->rules_version, 'requires_review' => $episode->requires_review,
                    ], JSON_THROW_ON_ERROR | JSON_UNESCAPED_UNICODE) : null,
                    'failure_reason' => $episode->failure_reason,
                    'created_at' => $episode->created_at, 'updated_at' => $episode->updated_at,
                ]);
            }
        });
    }

    public function down(): void
    {
        throw new RuntimeException('Restore a backup to avoid losing analysis history.');
    }
};
