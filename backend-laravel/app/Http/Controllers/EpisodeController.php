<?php

namespace App\Http\Controllers;

use App\Models\Episode;
use App\Models\User;
use App\Services\EpisodePdf;
use App\Services\EpisodeService;
use Barryvdh\DomPDF\Facade\Pdf;
use Illuminate\Http\Request;
use Illuminate\Http\UploadedFile;
use Illuminate\Support\Facades\Auth;
use Illuminate\Support\Facades\DB;
use Illuminate\Support\Facades\Http;
use Illuminate\Support\Facades\Validator;
use RuntimeException;

class EpisodeController extends Controller
{
    private const LIST_FIELDS = ['id', 'user_id', 'filename', 'created_at', 'diagnosis_code', 'status', 'quality_score'];

    public function doctorIndex()
    {
        abort_if(Auth::user()->isAdmin(), 403);
        $myStats = Episode::where('user_id', Auth::id())
            ->where('status', 'completed')
            ->selectRaw('AVG(quality_score) as avg_score, COUNT(*) as total')->first();
        $episodes = Episode::where('user_id', Auth::id())->latest()->orderByDesc("id")->paginate(10, self::LIST_FIELDS);
        $hasRules = DB::table('clinical_rule_sets')->exists();
        return view('dashboard.doctor', compact('episodes', 'myStats', 'hasRules'));
    }

    public function chiefIndex(Request $request)
    {
        abort_unless(Auth::user()->isChief(), 403);
        $validator = Validator::make($request->query(), [
            'doctor_id' => 'nullable|integer|min:1',
            'from' => 'nullable|date_format:Y-m-d',
            'to' => ['nullable', 'date_format:Y-m-d', ...($request->filled('from') ? ['after_or_equal:from'] : [])],
            'diagnosis' => ['nullable', 'string', 'regex:/^[Ii][0-9]{2}(?:\.[0-9]{1,2})?$/D'],
        ]);
        if ($validator->fails()) {
            return redirect()->route('dashboard.chief')->withErrors($validator);
        }
        $filters = $validator->validated();
        $filters['diagnosis'] = strtoupper($filters['diagnosis'] ?? '');

        // Count documents by their latest state, not repeated analysis attempts.
        $documents = Episode::query()->where('user_id', '!=', Auth::id())
            ->when($filters['doctor_id'] ?? null, fn ($q, $id) => $q->where('user_id', $id))
            ->when($filters['from'] ?? null, fn ($q, $date) => $q->whereDate('created_at', '>=', $date))
            ->when($filters['to'] ?? null, fn ($q, $date) => $q->whereDate('created_at', '<=', $date))
            ->when($filters['diagnosis'], fn ($q, $code) => $q->where(function ($q) use ($code) {
                $q->where('diagnosis_code', $code);
                if (strlen($code) === 3) {
                    $q->orWhere('diagnosis_code', 'like', $code.'.%');
                }
            }));
        $staff = User::withTrashed()->where('id', '!=', Auth::id())
            ->where(fn ($q) => $q->where(fn ($q) => $q->where('role', 'doctor')->whereNull('deleted_at'))
                ->orWhereHas('episodes'));
        $doctors = (clone $staff)->orderBy('name')->get(['id', 'name', 'deleted_at']);
        $counts = (clone $documents)->select('user_id')
            ->selectRaw("COUNT(*) AS total, SUM(CASE WHEN status = 'completed' THEN 1 ELSE 0 END) AS completed,
                SUM(CASE WHEN status = 'pending' THEN 1 ELSE 0 END) AS pending,
                SUM(CASE WHEN status = 'failed' THEN 1 ELSE 0 END) AS failed,
                SUM(CASE WHEN status = 'completed' AND requires_review THEN 1 ELSE 0 END) AS review,
                AVG(CASE WHEN status = 'completed' THEN quality_score END) AS avg_score")
            ->groupBy('user_id');
        $doctorsStats = $staff->when($filters['doctor_id'] ?? null, fn ($q, $id) => $q->where('users.id', $id))
            ->leftJoinSub($counts, 'stats', 'users.id', '=', 'stats.user_id')
            ->select('users.id', 'users.name', 'users.deleted_at', 'stats.avg_score')
            ->selectRaw('COALESCE(stats.total, 0) AS total, COALESCE(stats.completed, 0) AS completed,
                COALESCE(stats.pending, 0) AS pending, COALESCE(stats.failed, 0) AS failed, COALESCE(stats.review, 0) AS review')
            ->orderBy('users.name')->get();
        $summary = [
            'total' => $doctorsStats->sum('total'),
            'completed' => $doctorsStats->sum('completed'),
            'pending' => $doctorsStats->sum('pending'),
            'failed' => $doctorsStats->sum('failed'),
            'review' => $doctorsStats->sum('review'),
            'avg_score' => (clone $documents)->where('status', 'completed')->avg('quality_score'),
        ];
        $episodes = $documents->with('user')->latest()->orderByDesc('id')->paginate(15, self::LIST_FIELDS)->withQueryString();
        return view('dashboard.chief', compact('doctorsStats', 'episodes', 'doctors', 'filters', 'summary'));
    }

    public function store(Request $request, EpisodeService $episodeService)
    {
        abort_if(Auth::user()->isAdmin(), 403);
        $request->validate([
            'files' => 'required|array|min:1|max:20',
            'diagnosis_code' => ['nullable', 'string', 'regex:/^[Ii]\\d{2}(?:\\.\\d{1,2})?$/'],
            'confirm_batch_diagnosis' => 'sometimes|accepted',
        ]);
        if ($request->filled('diagnosis_code') && count($request->file('files', [])) > 1 && !$request->boolean('confirm_batch_diagnosis')) {
            return back()->withErrors(['diagnosis_code' => 'Подтвердите применение одного диагноза ко всем файлам.']);
        }
        $successCount = 0;
        $errors = [];
        $diagnosis = $request->filled('diagnosis_code') ? strtoupper($request->input('diagnosis_code')) : null;
        foreach ($request->file('files', []) as $file) {
            if (!$file instanceof UploadedFile) {
                $errors[] = 'Некорректный элемент пакета файлов.';
                continue;
            }
            $validator = Validator::make(['file' => $file], ['file' => 'required|file|mimes:pdf|max:10240']);
            if ($validator->fails()) {
                $errors[] = $file->getClientOriginalName().': '.$validator->errors()->first();
                continue;
            }
            try {
                $episodeService->submit($file, (int) Auth::id(), $diagnosis);
                $successCount++;
            } catch (RuntimeException $error) {
                $reason = $error instanceof \Illuminate\Database\QueryException ? 'Хранилище недоступно.' : $error->getMessage();
                $errors[] = 'Ошибка в файле '.$file->getClientOriginalName().': '.$reason;
            }
        }
        $response = back()->with('success', 'Принято в очередь: '.$successCount.'. Ошибок: '.count($errors).'.');
        return $errors ? $response->withErrors($errors) : $response;
    }

    private function assertAccess(Episode $episode): void
    {
        abort_unless(!Auth::user()->isAdmin() && ((int) Auth::id() === (int) $episode->user_id || Auth::user()->isChief()), 403);
    }

    public function show(Request $request, Episode $episode)
    {
        $this->assertAccess($episode);
        $runs = $episode->runs()->latest('id')->get(['id', 'status', 'rules_version', 'failure_reason', 'created_at']);
        $selectedRun = $request->query('run');
        abort_if($selectedRun !== null && (!is_string($selectedRun) || !ctype_digit($selectedRun)), 404);
        $evidenceRun = $selectedRun !== null
            ? $episode->runs()->where('status', 'completed')->findOrFail((int)$selectedRun)
            : $episode->runs()->where('status', 'completed')->latest('id')->first();
        // Never mix the evidence from an old run with the current score or rule version.
        if ($selectedRun !== null && $evidenceRun) {
            $snapshot = $evidenceRun->result ?? [];
            $episode->forceFill([
                'diagnosis_code' => $snapshot['diagnosis'] ?? null, 'quality_score' => $snapshot['quality_score'] ?? null,
                'check_results' => $snapshot['results'] ?? [], 'extracted_facts' => $snapshot['extracted_facts'] ?? [],
                'analysis_warnings' => $snapshot['warnings'] ?? [], 'rules_version' => $evidenceRun->rules_version,
                'status' => 'completed', 'failure_reason' => null,
            ]);
        }
        $proof = $evidenceRun && ($episode->status === 'completed') ? ($evidenceRun->result ?? []) : [];
        $pageCount = min(200, (int)($proof['page_count'] ?? 0));
        $page = max(1, min(max(1, $pageCount), (int)$request->query('page', 1)));
        $ruleSources = $this->ruleSources($proof['results'] ?? []);
        return response()->view('episodes.show', compact('episode', 'runs', 'evidenceRun', 'proof', 'pageCount', 'page', 'ruleSources', 'selectedRun'))->header('Cache-Control', 'private, no-store');
    }

    private function ruleSources(array $results): array
    {
        $ids = array_values(array_unique(array_filter(array_column($results, 'source_id'))));
        if (!$ids) {
            return [];
        }
        return DB::table('clinical_guidelines')->whereIn('source_id', $ids)
            ->get(['id','source_id','sha256','title','source_status'])
            ->keyBy(fn ($source) => $source->source_id.':'.$source->sha256)->all();
    }

    public function pageImage(Episode $episode, int $run, int $page)
    {
        $this->assertAccess($episode);
        $analysis = $episode->runs()->where('status', 'completed')->findOrFail($run);
        $proof = $analysis->result ?? [];
        abort_unless($page >= 1 && $page <= min(200, (int)($proof['page_count'] ?? 0)), 404);
        $stream = $this->openPdf($episode);
        abort_unless(!empty($proof['document_sha256']) && hash_equals($proof['document_sha256'], hash_file('sha256', stream_get_meta_data($stream)['uri'])), 409);
        try {
            $response = Http::connectTimeout(5)->timeout(20)
                ->withHeaders(['X-Audit-Token' => config('services.python_api.token', '')])
                ->attach('file', $stream, 'document.pdf')
                ->post(rtrim(config('services.python_api.url'), '/').'/render_page', ['page' => $page]);
            abort_unless($response->successful() && $response->header('Content-Type') === 'image/png', 502);
            return response($response->body(), 200, ['Content-Type' => 'image/png', 'Cache-Control' => 'private, no-store', 'X-Content-Type-Options' => 'nosniff']);
        } catch (\Illuminate\Http\Client\ConnectionException $error) {
            abort(502, 'Сервис просмотра PDF недоступен.');
        } finally {
            fclose($stream);
        }
    }

    public function retry(Request $request, Episode $episode, EpisodeService $service)
    {
        $this->assertAccess($episode);
        abort_unless((int) Auth::id() === (int) $episode->user_id, 403);
        try {
            $data = $request->validate(['diagnosis_code' => ['nullable', 'string', 'regex:/^[Ii]\d{2}(?:\.\d{1,2})?$/D']]);
            $code = isset($data['diagnosis_code']) ? strtoupper($data['diagnosis_code']) : null;
            $service->retry($episode, $code, array_key_exists('diagnosis_code', $data));
        } catch (RuntimeException $error) {
            return back()->withErrors(['retry' => 'Не удалось поставить повторный анализ в очередь.']);
        }
        return back()->with('success', 'Повторный анализ поставлен в очередь.');
    }

    public function statuses(Request $request)
    {
        abort_if($request->user()->isAdmin(), 403);
        $data = $request->validate(['ids' => 'required|array|max:15', 'ids.*' => 'integer|min:1']);
        $statuses = Episode::whereIn('id', $data['ids'])
            ->when(!$request->user()->isChief(), fn ($q) => $q->where('user_id', $request->user()->id))
            ->select('id', 'status')
            ->addSelect(['latest_status' => DB::table('analysis_runs')->select('status')
                ->whereColumn('episode_id', 'episodes.id')->latest('id')->limit(1)])
            ->get()->mapWithKeys(fn ($ep) => [$ep->id => $ep->latest_status ?? $ep->status]);
        return response()->json($statuses)->header('Cache-Control', 'private, no-store');
    }

    public function status(Episode $episode)
    {
        $this->assertAccess($episode);
        return response()->json(['status' => $episode->runs()->latest('id')->value('status') ?? $episode->status]);
    }

    private function openPdf(Episode $episode)
    {
        abort_unless($episode->file_path && \Illuminate\Support\Facades\Storage::disk('local')->exists($episode->file_path), 404);
        try {
            return EpisodePdf::open($episode);
        } catch (RuntimeException) {
            abort(409, 'Не удалось прочитать или проверить исходный PDF.');
        }
    }

    public function download(Episode $episode)
    {
        $this->assertAccess($episode);
        $pdf = $this->openPdf($episode);
        return response()->streamDownload(static function () use ($pdf) {
            fpassthru($pdf);
            fclose($pdf);
        }, $episode->filename, ['Content-Type' => 'application/pdf', 'Cache-Control' => 'private, no-store']);
    }

    public function destroy(Episode $episode)
    {
        $this->assertAccess($episode);
        abort_unless((int) Auth::id() === (int) $episode->user_id, 403);
        DB::transaction(function () use ($episode) {
            $locked = Episode::lockForUpdate()->findOrFail($episode->id);
            $locked->runs()->whereIn('status', ['pending', 'processing'])->update(['status' => 'cancelled']);
            $locked->delete();
        });
        return back()->with('success', 'Эпикриз успешно удалён.');
    }

    public function export(Request $request, Episode $episode)
    {
        $this->assertAccess($episode);
        $run = $request->query('run');
        abort_if($run !== null && (!is_string($run) || !ctype_digit($run)), 404);
        $selected = $run !== null ? $episode->runs()->where('status','completed')->findOrFail((int)$run)
            : $episode->runs()->where('status','completed')->latest('id')->first();
        if ($run !== null && $selected) {
            $snapshot = $selected->result ?? [];
            $episode->forceFill(['diagnosis_code'=>$snapshot['diagnosis'] ?? null, 'quality_score'=>$snapshot['quality_score'] ?? null,
                'check_results'=>$snapshot['results'] ?? [], 'extracted_facts'=>$snapshot['extracted_facts'] ?? [],
                'analysis_warnings'=>$snapshot['warnings'] ?? [],
                'rules_version'=>$selected->rules_version, 'status'=>'completed']);
        }
        abort_unless($episode->status === 'completed', 409);
        return Pdf::loadView('episodes.report', [
            'episode' => $episode, 'reportRun' => $selected,
            'ruleSources' => $this->ruleSources($episode->check_results ?? []),
        ])
            ->download('Otchet_'.($episode->diagnosis_code ?? 'unknown').'_'.date('d.m.Y').'.pdf');
    }
}
