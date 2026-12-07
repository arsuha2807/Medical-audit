<?php

namespace App\Services;

use App\Models\Episode;
use Illuminate\Http\UploadedFile;
use Illuminate\Support\Facades\Log;
use Illuminate\Support\Facades\Storage;
use RuntimeException;
use Throwable;

class EpisodeService
{
    public function __construct(private AuditService $auditService)
    {
    }

    public function analyze(UploadedFile $file, int $userId, ?string $diagnosis = null): Episode
    {
        $episode = null;
        $path = null;
        try {
            $path = $file->store('epicrisis', 'local');
            if (! is_string($path) || $path === '') {
                throw new RuntimeException('Не удалось сохранить файл.');
            }
            $episode = Episode::create([
                'user_id' => $userId, 'filename' => $file->getClientOriginalName(),
                'status' => 'pending', 'file_path' => $path,
            ]);
            $result = $this->auditService->analyze($file, $diagnosis);
            $episode->update([
                'diagnosis_code' => $result['diagnosis'], 'quality_score' => $result['quality_score'],
                'extracted_facts' => $result['extracted_facts'], 'check_results' => $result['results'],
                'analysis_warnings' => $result['warnings'], 'rules_version' => $result['rules_version'],
                'analysis_id' => $result['analysis_id'], 'requires_review' => $result['requires_review'],
                'status' => 'completed', 'failure_reason' => null,
            ]);
            return $episode;
        } catch (Throwable $error) {
            $reason = $error instanceof RuntimeException ? $error->getMessage() : 'Не удалось обработать файл.';
            // Database exceptions may contain SQL and document contents; never expose them.
            if ($error instanceof \Illuminate\Database\QueryException) {
                $reason = 'Ошибка сохранения результата. Повторите загрузку позже.';
            }
            try {
                if ($episode !== null) {
                    $episode->update(['status' => 'failed', 'failure_reason' => mb_substr($reason, 0, 500)]);
                } elseif ($path) {
                    Storage::disk('local')->delete($path);
                }
            } catch (Throwable $cleanupError) {
                Log::error('Episode failure cleanup failed', ['episode_id' => $episode?->id, 'type' => $cleanupError::class]);
            }
            Log::warning('Episode analysis failed', ['episode_id' => $episode?->id, 'type' => $error::class]);
            throw new RuntimeException($reason, 0, $error);
        }
    }
}
