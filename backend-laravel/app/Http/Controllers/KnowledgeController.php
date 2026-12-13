<?php

namespace App\Http\Controllers;

use Illuminate\Http\Request;
use Illuminate\Support\Facades\DB;

class KnowledgeController extends Controller
{
    public function index()
    {
        abort_unless(auth()->user()->isAdmin() || auth()->user()->isChief(), 403);
        $runs = DB::table('knowledge_sync_runs')->orderByDesc('id')->paginate(10);
        $hasSources = $this->hasSources();
        return view('guidelines.sync', compact('runs', 'hasSources'));
    }

    private function hasSources(): bool
    {
        return DB::table('clinical_guidelines')->whereNotNull('document')->exists();
    }

    public function sync(Request $request)
    {
        abort_unless(auth()->user()->isAdmin(), 403);
        $data = $request->validate([
            'mode' => 'prohibited', 'source_ids' => 'prohibited',
            'diagnosis_code' => ['nullable', 'regex:/^I[0-9]{2}(?:\.[0-9]{1,2})?$/iD'],
            'operation' => 'nullable|in:official,rebuild',
        ]);
        $mode = $data['operation'] ?? 'official';
        if ($mode === 'rebuild' && !$this->hasSources()) {
            return back()->withErrors(['operation' => 'Сначала загрузите клинические рекомендации Минздрава.']);
        }
        $code = $mode === 'official' && isset($data['diagnosis_code']) ? strtoupper($data['diagnosis_code']) : null;
        $created = DB::transaction(function () use ($code, $mode) {
            DB::select('SELECT pg_advisory_xact_lock(78162028)');
            if (DB::table('knowledge_sync_runs')->whereIn('status', ['pending','processing'])->exists()) {
                return false;
            }
            DB::table('knowledge_sync_runs')->insert([
                'mode' => $mode,
                'diagnosis_code' => $code,
                'status' => 'pending', 'requested_by' => auth()->id(), 'created_at' => now(),
            ]);
            return true;
        });
        return back()->with('success', $created ? 'Синхронизация поставлена в очередь.' : 'Синхронизация уже выполняется или ожидает запуска.');
    }

    public function publish(Request $request, int $id)
    {
        abort_unless(auth()->user()->isChief(), 403);
        $data = $request->validate([
            'code' => ['required','regex:/^I\d{2}(?:\.\d{1,2})?$/D'],
            'confirm' => 'required|accepted',
            'adult_scope' => 'required|accepted',
            'draft_token' => 'required|string|size:64',
            'items' => 'required|array|max:100',
            'items.*.include' => 'nullable|in:1',
            'items.*.mode' => 'required|in:review,verified',
            'items.*.dosage' => 'nullable|string|max:200',
            'items.*.required' => 'nullable|in:1',
        ]);
        $source = DB::table('clinical_guidelines')->where('id', $id)->first();
        abort_unless($source, 404);
        if (!hash_equals(hash('sha256', $source->draft_rules ?? '[]'), $data['draft_token'])) {
            return back()->withErrors(['publish' => 'Кандидаты обновились. Обновите страницу и проверьте выбранные критерии повторно.']);
        }
        $official = json_decode($source->official_metadata ?? 'null', true);
        if ($source->source_status !== 'active' || !$source->catalog_checked_at
            || ($official['Status'] ?? null) !== 0 || ($official['ApplyStatusCalculated'] ?? null) !== 1
            || !in_array($data['code'], json_decode($source->icd_codes, true) ?? [], true)) {
            return back()->withErrors(['publish' => 'Редакция или код МКБ не подтверждены.']);
        }
        $candidates = json_decode($source->draft_rules, true) ?? [];
        $rules = [];
        foreach ($data['items'] as $index => $item) {
            if (empty($item['include'])) continue;
            if (!ctype_digit((string)$index) || !isset($candidates[$index])) abort(422);
            $rule = $candidates[$index];
            $review = $item['mode'] === 'review';
            $dose = trim($item['dosage'] ?? '');
            // No executable medical condition is inferred from an arbitrary mention.
            // The specialist must choose an exact documented dose or review-only mode.
            if (!$review && (!$dose || !preg_match('/(?<![\p{L}\d.,])'.preg_quote($dose, '/').'(?![\p{L}\d.,])/iu', $rule['source_text'] ?? ''))) {
                return back()->withErrors(['publish' => 'Подтверждённая дозировка должна дословно присутствовать в исходном фрагменте.']);
            }
            $rule['dosage'] = $review ? '' : $dose;
            $rule['required'] = !$review && !empty($item['required']);
            $rule['review_applicability'] = $review;
            $rule['source_sha256'] = $source->sha256;
            $rules[] = $rule;
        }
        if (!$rules) return back()->withErrors(['publish' => 'Выберите хотя бы один проверенный критерий.']);
        DB::table('knowledge_publications')->insert([
            'guideline_id' => $id, 'source_id' => $source->source_id, 'reviewed_by' => auth()->id(),
            'adult_scope_confirmed' => true, 'rules' => json_encode([$data['code'] => $rules], JSON_THROW_ON_ERROR | JSON_UNESCAPED_UNICODE),
            'status' => 'pending', 'created_at' => now(),
        ]);
        return back()->with('success', 'Проверенные критерии переданы на структурную валидацию и публикацию.');
    }

    public function sourceStatus(Request $request, int $id)
    {
        abort_unless(auth()->user()->isChief(), 403);
        $data = $request->validate([
            'status' => 'required|in:active,withdrawn,unverified',
            'confirm' => 'required|accepted',
        ]);
        $source = DB::table('clinical_guidelines')->where('id', $id)->first();
        abort_unless($source, 404);
        DB::table('clinical_guidelines')->where('id', $id)->update([
            'source_status' => $data['status'], 'source_checked_at' => now(), 'source_checked_by' => auth()->id(),
        ]);
        return back()->with('success', 'Статус источника записан. Это не публикация клинических правил.');
    }
}
