<?php

namespace App\Http\Controllers;

use Illuminate\Http\Request;
use Illuminate\Support\Facades\DB;

class GuidelineController extends Controller
{
    public function index(Request $request)
    {
        $input = $request->query('code', '');
        $code = is_string($input) ? trim($input) : '';
        $normalized = self::normalizeSearchCode($input);
        $searchError = $normalized === null
            ? 'Введите код МКБ-10 класса I00–I99, например I50 или I50.0.'
            : null;
        if ($normalized !== null) {
            $code = $normalized;
        }
        $query = DB::table('clinical_guidelines')
            ->select('id', 'title', 'source_id', 'icd_codes', 'age_group', 'approval_year', 'source_status', 'official_metadata', 'catalog_checked_at')
            ->selectRaw("jsonb_array_length(COALESCE(automatic_rules, '[]'::jsonb)) as prepared_count")
            ->where(function ($query) {
                $query->whereRaw("lower(coalesce(age_group, '')) like ?", ['%взросл%'])
                    ->orWhereRaw("lower(coalesce(age_group, '')) like ?", ['%adult%']);
            })
            ->orderBy('imported_at', 'desc')->orderByDesc('id');
        if ($searchError !== null) {
            $query->whereRaw('1 = 0');
        } elseif ($code !== '') {
            $query->where(function ($query) use ($code) {
                $query->whereJsonContains('icd_codes', $code);
                if (strlen($code) === 3) {
                    $query->orWhereRaw(
                        'EXISTS (SELECT 1 FROM jsonb_array_elements_text(clinical_guidelines.icd_codes) AS codes(code) WHERE codes.code LIKE ?)',
                        [$code.'.%']
                    );
                }
            });
        }
        $guidelines = $query->paginate(20)->withQueryString()->through(fn ($source) => $this->describe($source));
        $sourceCount = DB::table('clinical_guidelines')->count();
        $codeCount = DB::selectOne('SELECT count(DISTINCT code) AS total FROM clinical_guidelines, jsonb_array_elements_text(icd_codes) AS codes(code)')->total;
        return view('guidelines.index', compact('guidelines', 'code', 'searchError', 'sourceCount', 'codeCount'));
    }

    // This normalization is for catalogue search only, not for patient diagnosis.
    public static function normalizeSearchCode(mixed $input): ?string
    {
        if (!is_string($input)) {
            return null;
        }
        $code = strtoupper(strtr(trim($input), ['І' => 'I', 'і' => 'I']));
        if ($code === '') {
            return '';
        }
        if (preg_match('/^[0-9]{2}(?:\.[0-9]{1,2})?$/D', $code)) {
            $code = 'I'.$code;
        }
        return preg_match('/^I[0-9]{2}(?:\.[0-9]{1,2})?$/D', $code) ? $code : null;
    }

    public function pdf(int $id)
    {
        $source = DB::table('clinical_guidelines')->where('id', $id)->first();
        abort_unless($source && preg_match('/взросл|adult/iu', $source->age_group ?? ''), 404);
        abort_unless(preg_match('/^\d{1,6}_\d{1,3}-[a-f0-9]{64}\.pdf$/D', $source->pdf_path), 404);
        $path = '/var/lib/medaudit/guidelines/'.$source->pdf_path;
        abort_unless(is_readable($path) && hash_equals($source->sha256, hash_file('sha256', $path)), 404);
        return response()->file($path, ['Content-Type' => 'application/pdf', 'Cache-Control' => 'private, no-store']);
    }

    public function attributes(int $id)
    {
        $source = DB::table('clinical_guidelines')->where('id', $id)
            ->select('age_group', 'source_id', 'sha256')
            ->selectRaw("document #>> '{attribute_extraction,file_sha256}' AS file_hash")->first();
        abort_unless($source && preg_match('/взросл|adult/iu', $source->age_group ?? ''), 404);
        $filename = $source->source_id.'-'.$source->sha256.'.json';
        abort_unless($source->file_hash && preg_match('/^\d{1,6}_\d{1,3}-[a-f0-9]{64}\.json$/D', $filename), 404);
        $path = '/var/lib/medaudit/guidelines/'.$filename;
        abort_unless(is_readable($path) && hash_equals($source->file_hash, hash_file('sha256', $path)), 404);
        return response()->download($path, $source->source_id.'.json', [
            'Content-Type' => 'application/json', 'Cache-Control' => 'private, no-store',
        ]);
    }

    public function show(int $id)
    {
        $guideline = DB::table('clinical_guidelines')->where('id', $id)->first();
        abort_unless($guideline && preg_match('/взросл|adult/iu', $guideline->age_group ?? ''), 404);
        $guideline = $this->describe($guideline);
        $document = json_decode($guideline->document ?? 'null', true) ?? [];
        $sections = $document['sections'] ?? [];
        $drugGroups = collect(json_decode($guideline->examples, true) ?? [])->groupBy('drug')->sortKeys()
            ->map(fn ($mentions) => $mentions->groupBy('text')->map(fn ($sameText) => [
                'text' => $sameText->first()['text'],
                'pages' => $sameText->pluck('page')->unique()->sort()->values()->all(),
            ])->values());
        $automaticRules = json_decode($guideline->automatic_rules ?? '[]', true) ?? [];
        $automaticGroups = collect($automaticRules)->groupBy('drug')->sortKeys();
        $unresolvedFragments = $document['attribute_extraction']['unresolved_fragments'] ?? [];
        $classifiedFragments = $document['attribute_extraction']['classified_fragments'] ?? [];
        $drafts = DB::table('clinical_rule_drafts')->where('guideline_id', $id)
            ->orderByDesc('id')->paginate(10);
        $versions = DB::table('clinical_guidelines')->whereRaw("split_part(source_id, '_', 1) = ?", [explode('_', $guideline->source_id)[0]])
            ->where('id', '!=', $id)->orderByDesc('imported_at')->get(['id','source_id','sha256','source_status','imported_at']);
        $publications = auth()->user()->isChief() || auth()->user()->isAdmin()
            ? DB::table('knowledge_publications')->where('guideline_id', $id)->orderByDesc('id')->limit(20)->get() : collect();
        return view('guidelines.show', compact('guideline', 'document', 'drafts','versions','publications', 'sections', 'drugGroups', 'automaticRules','automaticGroups','unresolvedFragments','classifiedFragments'));
    }

    private function describe(object $source): object
    {
        [$source->document_number, $source->edition] = explode('_', $source->source_id, 2);
        $source->registry_url = 'https://cr.minzdrav.gov.ru/preview-cr/'.rawurlencode($source->source_id);
        $official = json_decode($source->official_metadata ?? 'null', true) ?? [];
        $source->official_current = (bool) ($source->catalog_checked_at ?? null)
            && ($official['Status'] ?? null) === 0 && ($official['ApplyStatusCalculated'] ?? null) === 1;
        $date = $official['PublishDateStr'] ?? '';
        $source->publication_date = preg_match('/^\d{4}-\d{2}-\d{2}/', $date) ? substr($date, 8, 2).'.'.substr($date, 5, 2).'.'.substr($date, 0, 4) : null;
        return $source;
    }
}
