<?php

namespace App\Services;

use App\Jobs\AnalyzeEpisode;
use App\Models\Episode;
use App\Models\AnalysisRun;
use Illuminate\Http\UploadedFile;
use Illuminate\Support\Facades\Bus;
use Illuminate\Support\Facades\DB;
use Illuminate\Support\Facades\Log;
use RuntimeException;
use Throwable;

class EpisodeService
{
    public function submit(UploadedFile $file, int $userId, ?string $diagnosis): Episode
    {
        $size = $file->getSize();
        $hash = hash_file('sha256', $file->getPathname());
        if ($hash === false) {
            throw new RuntimeException('Не удалось прочитать файл.');
        }
        $path = EpisodePdf::store($file, $hash);
        try {
            return DB::transaction(function () use ($file, $userId, $diagnosis, $path, $size, $hash) {
                $episode = Episode::create([
                    'user_id' => $userId, 'filename' => $file->getClientOriginalName(),
                    'file_path' => $path, 'file_size' => $size, 'file_sha256' => $hash,
                    'requested_diagnosis' => $diagnosis, 'status' => 'pending',
                ]);
                $this->enqueue($episode, $diagnosis);
                return $episode;
            });
        } catch (Throwable $error) {
            // Do not unlink on an ambiguous transaction outcome; reconcile orphan files offline.
            Log::warning('Episode submission failed', ['type' => $error::class]);
            throw new RuntimeException('Не удалось принять документ в очередь.', 0, $error);
        }
    }

    private function enqueue(Episode $episode, ?string $diagnosis): void
    {
        $version = DB::table('clinical_rule_sets')->latest('id')->value('version');
        $run = $episode->runs()->create([
            'status' => 'pending', 'requested_diagnosis' => $diagnosis, 'rules_version' => $version,
        ]);
        $episode->update(['status' => 'pending', 'failure_reason' => null, 'rules_version' => $version,
            'requested_diagnosis' => $diagnosis, 'diagnosis_code' => null, 'quality_score' => null,
            'check_results' => null, 'extracted_facts' => null, 'analysis_warnings' => null,
            'analysis_id' => null, 'requires_review' => false]);
        Bus::dispatch((new AnalyzeEpisode($run->id))->onConnection('database'));
    }

    public function retry(Episode $episode, ?string $diagnosis = null, bool $override = false): void
    {
        DB::transaction(function () use ($episode, $diagnosis, $override) {
            $locked = Episode::lockForUpdate()->findOrFail($episode->id);
            abort_unless(in_array($locked->status, ['failed', 'completed'], true), 409);
            $this->enqueue($locked, $override ? $diagnosis : $locked->requested_diagnosis);
        });
    }

    public function process(int $id, AuditService $audit): void
    {
        // Claim once; duplicate delivery cannot overwrite a completed report.
        if (! AnalysisRun::whereKey($id)->where('status', 'pending')->update(['status' => 'processing'])) {
            return;
        }
        $run = AnalysisRun::findOrFail($id);
        $episode = Episode::find($run->episode_id);
        if (!$episode) {
            $this->fail($id, 'Документ недоступен.');
            return;
        }
        try {
            $pdf = EpisodePdf::open($episode);
            $path = stream_get_meta_data($pdf)['uri'];
            $result = $audit->analyze(new UploadedFile($path, $episode->filename, 'application/pdf', null, true), $run->requested_diagnosis, $run->rules_version);
            if (isset($result['document_sha256']) && !hash_equals(hash_file('sha256', $path), $result['document_sha256'])) {
                throw new RuntimeException('Результат не соответствует исходному документу.');
            }
            DB::transaction(function () use ($episode, $run, $result) {
                if (!Episode::lockForUpdate()->find($episode->id)
                    || !AnalysisRun::whereKey($run->id)->where('status', 'processing')->exists()) {
                    return;
                }
                $run->update(['status' => 'completed', 'result' => $result]);
                $episode->update([
                    'diagnosis_code' => $result['diagnosis'], 'quality_score' => $result['quality_score'],
                    'extracted_facts' => $result['extracted_facts'], 'check_results' => $result['results'],
                    'analysis_warnings' => $result['warnings'], 'rules_version' => $result['rules_version'],
                    'analysis_id' => $result['analysis_id'], 'requires_review' => $result['requires_review'],
                    'status' => 'completed', 'failure_reason' => null,
                ]);
            });
        } catch (Throwable $error) {
            $reason = $error instanceof RuntimeException && !($error instanceof \Illuminate\Database\QueryException)
                ? $error->getMessage() : 'Не удалось обработать документ.';
            $this->fail($id, $reason);
            Log::warning('Episode analysis failed', ['run_id' => $id, 'type' => $error::class]);
        }
    }

    public function fail(int $id, string $reason): void
    {
        DB::transaction(function () use ($id, $reason) {
            $episodeId = AnalysisRun::whereKey($id)->value('episode_id');
            if (!$episodeId || !Episode::lockForUpdate()->find($episodeId)) {
                return;
            }
            $run = AnalysisRun::lockForUpdate()->find($id);
            if (!$run || !in_array($run->status, ['pending', 'processing'], true)) {
                return;
            }
            $reason = mb_substr($reason, 0, 500);
            $run->update(['status' => 'failed', 'failure_reason' => $reason]);
            Episode::whereKey($run->episode_id)->where('status', 'pending')->update([
                'status' => 'failed', 'failure_reason' => $reason,
            ]);
        });
    }
}
