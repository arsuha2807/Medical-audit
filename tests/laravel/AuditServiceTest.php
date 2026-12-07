<?php

namespace Tests\Feature;

use App\Services\AuditService;
use Illuminate\Http\Client\ConnectionException;
use Illuminate\Http\UploadedFile;
use Illuminate\Support\Facades\Http;
use RuntimeException;
use Tests\TestCase;

class AuditServiceTest extends TestCase
{
    public static function analysisPayload(): array
    {
        return [
            'analysis_id' => '84951768-f309-480d-aad8-636c62c3913c', 'diagnosis' => 'I25.1',
            'quality_score' => 50.0,
            'results' => [['drug' => 'Аспирин', 'dosage' => '75 мг', 'condition' => '', 'status' => 'COMPLIANT']],
            'extracted_facts' => [['fact_type' => 'drug', 'fact_name' => 'Аспирин', 'fact_value' => '75',
                                   'fact_unit' => 'мг', 'assertion' => 'present']],
            'warnings' => ['Демонстрационные правила'], 'rules_version' => '0123456789abcdef', 'requires_review' => true,
        ];
    }

    public function test_valid_response_and_service_token(): void
    {
        config(['services.python_api.url' => 'http://127.0.0.1:8001', 'services.python_api.token' => 'token']);
        Http::preventStrayRequests();
        Http::fake(['*/check_epicrisis' => Http::response(self::analysisPayload())]);
        $result = app(AuditService::class)->analyze(UploadedFile::fake()->create('x.pdf', 1, 'application/pdf'));
        $this->assertSame('I25.1', $result['diagnosis']);
        Http::assertSent(fn ($request) => $request->hasHeader('X-Audit-Token', 'token'));
    }

    public function test_incompatible_response_is_rejected(): void
    {
        Http::fake(['*' => Http::response(['quality_score' => 101])]);
        $this->expectException(RuntimeException::class);
        app(AuditService::class)->analyze(UploadedFile::fake()->create('x.pdf'));
    }

    public function test_connection_failure_has_safe_message(): void
    {
        Http::fake(fn () => throw new ConnectionException('private connection details'));
        try {
            app(AuditService::class)->analyze(UploadedFile::fake()->create('x.pdf'));
            $this->fail('Connection error expected');
        } catch (RuntimeException $error) {
            $this->assertStringContainsString('не отвечает', $error->getMessage());
            $this->assertStringNotContainsString('private', $error->getMessage());
        }
    }

    public function test_server_error_body_is_not_exposed(): void
    {
        Http::fake(['*' => Http::response('private traceback', 500)]);
        try {
            app(AuditService::class)->analyze(UploadedFile::fake()->create('x.pdf'));
            $this->fail('Server error expected');
        } catch (RuntimeException $error) {
            $this->assertStringNotContainsString('traceback', $error->getMessage());
        }
    }

    public function test_unknown_score_is_preserved(): void
    {
        $data = self::analysisPayload();
        $data['quality_score'] = null;
        Http::fake(['*' => Http::response($data)]);
        $this->assertNull(app(AuditService::class)->analyze(UploadedFile::fake()->create('x.pdf'))['quality_score']);
    }
}
