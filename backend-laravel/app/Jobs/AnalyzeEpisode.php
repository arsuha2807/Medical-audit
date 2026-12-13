<?php

namespace App\Jobs;

use App\Services\AuditService;
use App\Services\EpisodeService;
use Illuminate\Contracts\Queue\ShouldQueue;
use Illuminate\Foundation\Queue\Queueable;
use Throwable;

class AnalyzeEpisode implements ShouldQueue
{
    use Queueable;

    public int $tries = 1;
    public int $timeout = 135;
    public bool $failOnTimeout = true;

    public function __construct(public int $runId) {}

    public function handle(EpisodeService $episodes, AuditService $audit): void
    {
        $episodes->process($this->runId, $audit);
    }

    public function failed(?Throwable $error): void
    {
        app(EpisodeService::class)->fail($this->runId, 'Фоновая обработка прервана.');
    }
}
