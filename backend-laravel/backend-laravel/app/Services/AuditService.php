<?php

namespace App\Services;

use Illuminate\Http\UploadedFile;
use Illuminate\Http\Client\ConnectionException;
use Illuminate\Support\Facades\Http;
use Illuminate\Support\Facades\Validator;
use RuntimeException;

class AuditService
{
    public function analyze(UploadedFile $file, ?string $diagnosis = null): array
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
                $diagnosis === null ? [] : ['diagnosis' => $diagnosis]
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
                'diagnosis' => ['required', 'string', 'regex:/^[A-Z]\\d{2}(?:\\.\\d{1,2})?$/'],
                'quality_score' => 'present|nullable|numeric|min:0|max:100',
                'results' => 'required|array',
                'results.*.drug' => 'required|string',
                'results.*.dosage' => 'present|string',
                'results.*.condition' => 'present|string',
                'results.*.status' => 'required|in:COMPLIANT,NON_COMPLIANT,CATEGORY_MISSING_REQUIRED,NOT_APPLICABLE,REVIEW_REQUIRED',
                'extracted_facts' => 'present|array',
                'extracted_facts.*.fact_type' => 'required|in:drug,procedure,lab',
                'extracted_facts.*.fact_name' => 'required|string',
                'extracted_facts.*.fact_value' => 'present|string',
                'extracted_facts.*.fact_unit' => 'present|string',
                'extracted_facts.*.assertion' => 'required|in:present,negated,planned,historical,uncertain',
                'warnings' => 'present|array',
                'warnings.*' => 'string',
                'rules_version' => ['required', 'string', 'regex:/^[a-f0-9]{16}$/'],
                'requires_review' => 'required|boolean',
            ]);
            if ($validator->fails()) {
                throw new RuntimeException('Сервис анализа вернул несовместимый формат результата.');
            }
            return $data;
        } catch (ConnectionException $error) {
            throw new RuntimeException('Сервис анализа не отвечает. Повторите загрузку позже.', 0, $error);
        } finally {
            fclose($stream);
        }
    }
}
