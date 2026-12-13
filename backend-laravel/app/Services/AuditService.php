<?php

namespace App\Services;

use Illuminate\Http\UploadedFile;
use Illuminate\Http\Client\ConnectionException;
use Illuminate\Support\Facades\Http;
use Illuminate\Support\Facades\Validator;
use RuntimeException;

class AuditService
{
    public function analyze(UploadedFile $file, ?string $diagnosis = null, ?string $rulesVersion = null): array
    {
        $stream = fopen($file->getPathname(), 'rb');
        if ($stream === false) {
            throw new RuntimeException('Не удалось прочитать загруженный файл.');
        }

        try {
            $request = Http::connectTimeout(config('services.python_api.connect_timeout', 5))
                ->timeout(config('services.python_api.timeout', 120))
                ->acceptJson()
                ->withHeaders(['X-Audit-Token' => config('services.python_api.token', '')])
                ->attach('file', $stream, $file->getClientOriginalName());
            $response = $request->post(
                rtrim(config('services.python_api.url', 'http://127.0.0.1:8001'), '/').'/check_epicrisis',
                array_filter(['diagnosis' => $diagnosis, 'rules_version' => $rulesVersion], fn ($value) => $value !== null)
            );

            if (! $response->successful()) {
                $detail = $response->json('detail');
                if ($response->status() === 422 && is_string($detail)) {
                    throw new RuntimeException(mb_substr($detail, 0, 300));
                }
                throw new RuntimeException('Сервис анализа недоступен (HTTP '.$response->status().').');
            }

            $data = $response->json();
            if (! is_array($data)) {
                throw new RuntimeException('Сервис анализа вернул некорректный ответ.');
            }
            $validator = Validator::make($data, [
                'analysis_id' => 'required|uuid',
                'diagnosis_name' => 'nullable|string|max:200',
                'diagnosis' => ['present', 'nullable', 'string', 'regex:/^[A-Z]\\d{2}(?:\\.\\d{1,2})?$/'],
                'quality_score' => 'present|nullable|numeric|min:0|max:100',
                'results' => 'present|array',
                'results.*.drug' => 'required|string',
                'results.*.dosage' => 'present|string',
                'results.*.condition' => 'present|string',
                'results.*.status' => 'required|in:COMPLIANT,NON_COMPLIANT,CATEGORY_MISSING_REQUIRED,NOT_APPLICABLE,REVIEW_REQUIRED',
                'results.*.episode_pages' => 'sometimes|array',
                'results.*.episode_pages.*' => 'required|integer|min:1|max:200',
                'extracted_facts' => 'present|array',
                'extracted_facts.*.fact_type' => 'required|in:drug,procedure,lab',
                'extracted_facts.*.fact_name' => 'required|string',
                'extracted_facts.*.fact_value' => 'present|string',
                'extracted_facts.*.fact_unit' => 'present|string',
                'extracted_facts.*.assertion' => 'required|in:present,negated,planned,historical,uncertain',
                'warnings' => 'present|array',
                'warnings.*' => 'string',
                'allergy_conflicts' => 'sometimes|array',
                'allergy_conflicts.*.allergen' => 'required|string',
                'allergy_conflicts.*.allergy_text' => 'required|string',
                'allergy_conflicts.*.medication' => 'required|string',
                'allergy_conflicts.*.scope' => 'nullable|in:inpatient_treatment,discharge',
                'allergy_conflicts.*.kind' => 'required|in:confirmed_match,possible_match,drug_class',
                'allergy_conflicts.*.allergy_pages' => 'present|array',
                'allergy_conflicts.*.allergy_pages.*' => 'required|integer|min:1|max:200',
                'allergy_conflicts.*.medication_pages' => 'present|array',
                'allergy_conflicts.*.medication_pages.*' => 'required|integer|min:1|max:200',
                'rules_version' => ['present', 'nullable', 'string', 'regex:/^[a-f0-9]{16}$/'],
                'requires_review' => 'required|boolean',
                'document_sha256' => ['nullable', 'regex:/^[a-f0-9]{64}$/'],
                'page_count' => 'nullable|integer|min:0|max:200',
                'extracted_facts.*.fact_id' => 'nullable|string|max:32',
                'extracted_facts.*.boxes' => 'sometimes|array',
                'extracted_facts.*.boxes.*.page' => 'required|integer|min:1|max:200',
                'extracted_facts.*.boxes.*.x' => 'required|numeric|min:0|max:1',
                'extracted_facts.*.boxes.*.y' => 'required|numeric|min:0|max:1',
                'extracted_facts.*.boxes.*.w' => 'required|numeric|min:0|max:1',
                'extracted_facts.*.boxes.*.h' => 'required|numeric|min:0|max:1',
                'results.*.matched_fact_ids' => 'sometimes|array',
                'results.*.matched_fact_ids.*' => 'string|max:32',
            ]);
            if ($validator->fails()) {
                throw new RuntimeException('Сервис анализа вернул несовместимый формат результата.');
            }
            if ($rulesVersion !== null && $data['rules_version'] !== $rulesVersion) {
                throw new RuntimeException('Сервис вернул другую версию клинических правил.');
            }
            return $data;
        } catch (ConnectionException $error) {
            throw new RuntimeException('Сервис анализа не отвечает. Повторите загрузку позже.', 0, $error);
        } finally {
            fclose($stream);
        }
    }
}
