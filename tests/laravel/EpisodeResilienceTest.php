<?php

namespace Tests\Feature;

use App\Models\Episode;
use App\Models\User;
use Illuminate\Foundation\Testing\RefreshDatabase;
use Illuminate\Http\UploadedFile;
use Illuminate\Support\Facades\Http;
use Illuminate\Support\Facades\Storage;
use RuntimeException;
use Tests\TestCase;

class EpisodeResilienceTest extends TestCase
{
    use RefreshDatabase;

    private function episode(User $user, array $attributes = []): Episode
    {
        return Episode::create(array_merge([
            'user_id' => $user->id, 'filename' => 'x.pdf', 'status' => 'completed', 'quality_score' => 50,
            'diagnosis_code' => 'I25', 'check_results' => [], 'extracted_facts' => [],
        ], $attributes));
    }

    public function test_doctor_cannot_open_chief_dashboard_or_admin(): void
    {
        $doctor = User::factory()->create(['role' => 'doctor']);
        $this->actingAs($doctor)->get('/dashboard/chief')->assertForbidden();
        $this->get('/admin/users')->assertForbidden();
    }

    public function test_chief_can_open_dashboard(): void
    {
        $this->actingAs(User::factory()->create(['role' => 'chief']))->get('/dashboard/chief')->assertOk();
    }

    public function test_foreign_episode_routes_are_forbidden(): void
    {
        $episode = $this->episode(User::factory()->create());
        $this->actingAs(User::factory()->create());
        foreach (['', '/download', '/export'] as $suffix) {
            $this->get('/episodes/'.$episode->id.$suffix)->assertForbidden();
        }
        $this->delete('/episodes/'.$episode->id)->assertForbidden();
        $this->assertDatabaseHas('episodes', ['id' => $episode->id]);
    }

    public function test_missing_document_returns_404(): void
    {
        Storage::fake('local');
        $user = User::factory()->create();
        $episode = $this->episode($user, ['file_path' => 'missing.pdf']);
        $this->actingAs($user)->get('/episodes/'.$episode->id.'/download')->assertNotFound();
    }

    public function test_successful_upload_saves_full_result(): void
    {
        Storage::fake('local');
        Http::preventStrayRequests();
        Http::fake(['*' => Http::response(AuditServiceTest::analysisPayload())]);
        $user = User::factory()->create();
        $this->actingAs($user)->post('/episodes', [
            'files' => [UploadedFile::fake()->create('x.pdf', 1, 'application/pdf')],
        ])->assertRedirect()->assertSessionHasNoErrors();
        $episode = Episode::firstOrFail();
        $this->assertSame('completed', $episode->status);
        $this->assertSame('0123456789abcdef', $episode->rules_version);
        $this->assertTrue($episode->requires_review);
        Storage::disk('local')->assertExists($episode->file_path);
    }

    public function test_service_failure_creates_failed_episode_and_next_upload_recovers(): void
    {
        Storage::fake('local');
        Http::fakeSequence()->push(['detail' => 'unavailable'], 503)->push(AuditServiceTest::analysisPayload());
        $this->actingAs(User::factory()->create())->post('/episodes', [
            'files' => [UploadedFile::fake()->create('one.pdf', 1, 'application/pdf'),
                        UploadedFile::fake()->create('two.pdf', 1, 'application/pdf')],
        ])->assertRedirect()->assertSessionHasErrors();
        $this->assertSame(['failed', 'completed'], Episode::orderBy('id')->pluck('status')->all());
        $this->assertNotNull(Episode::first()->failure_reason);
    }

    public function test_manual_diagnosis_is_normalized_and_forwarded(): void
    {
        Storage::fake('local');
        Http::preventStrayRequests();
        Http::fake(['*' => Http::response(AuditServiceTest::analysisPayload())]);
        $user = User::factory()->create();

        $this->actingAs($user)->post('/episodes', [
            'files' => [UploadedFile::fake()->create('x.pdf', 1, 'application/pdf')],
            'diagnosis_code' => 'i25.1',
        ])->assertRedirect()->assertSessionHasNoErrors();

        Http::assertSent(fn ($request) => collect($request->data())->contains(
            fn ($part) => $part['name'] === 'diagnosis' && $part['contents'] === 'I25.1'
        ));
        $this->assertSame($user->id, Episode::firstOrFail()->user_id);
    }

    public function test_second_creation_failure_cannot_change_previous_episode(): void
    {
        Storage::fake('local');
        Http::fake(['*' => Http::response(AuditServiceTest::analysisPayload())]);
        $creations = 0;
        Episode::creating(function () use (&$creations) {
            if (++$creations === 2) {
                throw new RuntimeException('Simulated database failure');
            }
        });
        $this->actingAs(User::factory()->create())->post('/episodes', [
            'files' => [UploadedFile::fake()->create('one.pdf', 1, 'application/pdf'),
                        UploadedFile::fake()->create('two.pdf', 1, 'application/pdf')],
        ])->assertSessionHasErrors();
        $this->assertSame(1, Episode::count());
        $this->assertSame('completed', Episode::first()->status);
        $this->assertCount(1, Storage::disk('local')->allFiles());
    }

    public function test_deleting_episode_removes_document(): void
    {
        Storage::fake('local');
        Storage::disk('local')->put('epicrisis/x.pdf', 'pdf');
        $user = User::factory()->create();
        $episode = $this->episode($user, ['file_path' => 'epicrisis/x.pdf']);
        $this->actingAs($user)->delete('/episodes/'.$episode->id)->assertRedirect();
        Storage::disk('local')->assertMissing('epicrisis/x.pdf');
        $this->assertDatabaseMissing('episodes', ['id' => $episode->id]);
    }

    public function test_deleting_user_cleans_episode_documents(): void
    {
        Storage::fake('local');
        Storage::disk('local')->put('epicrisis/x.pdf', 'pdf');
        $user = User::factory()->create();
        $this->episode($user, ['file_path' => 'epicrisis/x.pdf']);
        $user->delete();
        Storage::disk('local')->assertMissing('epicrisis/x.pdf');
        $this->assertSame(0, Episode::count());
    }

    public function test_upload_count_is_limited(): void
    {
        $this->actingAs(User::factory()->create())->post('/episodes', [
            'files' => array_map(fn () => UploadedFile::fake()->create('x.pdf', 1, 'application/pdf'), range(1, 21)),
        ])->assertSessionHasErrors('files');
        $this->assertSame(0, Episode::count());
    }

    public function test_registration_cannot_assign_chief_role(): void
    {
        $this->post('/register', ['name' => 'Test', 'email' => 'new@example.com', 'password' => 'strong-password',
                                  'password_confirmation' => 'strong-password', 'role' => 'chief'])
            ->assertRedirect(route('dashboard'));
        $this->assertSame('doctor', User::where('email', 'new@example.com')->firstOrFail()->role);
    }

    public function test_unknown_score_and_review_are_shown(): void
    {
        $user = User::factory()->create();
        $episode = $this->episode($user, ['quality_score' => null, 'analysis_warnings' => ['Проверка врачом']]);
        $this->actingAs($user)->get('/episodes/'.$episode->id)->assertOk()->assertSee('Недостаточно данных')->assertSee('Проверка врачом');
    }

    public function test_pdf_export_still_works(): void
    {
        $user = User::factory()->create();
        $episode = $this->episode($user);
        $this->actingAs($user)->get('/episodes/'.$episode->id.'/export')->assertOk()->assertHeader('content-type', 'application/pdf');
    }
}
