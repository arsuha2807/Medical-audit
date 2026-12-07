<?php

namespace Tests\Feature;

use App\Models\User;
use Database\Seeders\RoleSeeder;
use Database\Seeders\DatabaseSeeder;
use Illuminate\Foundation\Testing\RefreshDatabase;
use Illuminate\Support\Facades\Hash;
use Tests\TestCase;

class UserAdministrationTest extends TestCase
{
    use RefreshDatabase;

    public function test_guest_is_redirected_from_protected_pages(): void
    {
        foreach (['/dashboard', '/dashboard/doctor', '/dashboard/chief', '/admin/users', '/profile'] as $url) {
            $this->get($url)->assertRedirect(route('login'));
        }
    }

    public function test_doctor_cannot_change_another_users_role_or_delete_them(): void
    {
        $doctor = User::factory()->create(['role' => 'doctor']);
        $other = User::factory()->create(['role' => 'doctor']);
        $this->actingAs($doctor)->patch('/admin/users/'.$other->id.'/role', ['role' => 'chief'])->assertForbidden();
        $this->delete('/admin/users/'.$other->id)->assertForbidden();
        $this->assertDatabaseHas('users', ['id' => $other->id, 'role' => 'doctor']);
    }

    public function test_chief_can_change_role_and_it_affects_dashboard(): void
    {
        $chief = User::factory()->create(['role' => 'chief']);
        $doctor = User::factory()->create(['role' => 'doctor']);
        $this->actingAs($chief)->patch('/admin/users/'.$doctor->id.'/role', ['role' => 'chief'])->assertRedirect();
        $this->actingAs($doctor->fresh())->get('/dashboard')->assertRedirect(route('dashboard.chief'));
    }

    public function test_invalid_role_is_rejected_without_changing_user(): void
    {
        $doctor = User::factory()->create(['role' => 'doctor']);
        $this->actingAs(User::factory()->create(['role' => 'chief']))
            ->patch('/admin/users/'.$doctor->id.'/role', ['role' => 'administrator'])
            ->assertSessionHasErrors('role');
        $this->assertSame('doctor', $doctor->fresh()->role);
    }

    public function test_chief_cannot_delete_their_own_account(): void
    {
        $chief = User::factory()->create(['role' => 'chief']);
        $this->actingAs($chief)->delete('/admin/users/'.$chief->id)->assertSessionHasErrors('error');
        $this->assertDatabaseHas('users', ['id' => $chief->id]);
    }

    public function test_local_demo_seed_restores_both_roles_without_duplicates(): void
    {
        $previous = $_ENV['DEMO_USER_PASSWORD'] ?? null;
        $_ENV['DEMO_USER_PASSWORD'] = 'QA-fixture-password-123!';
        try {
            $this->seed(RoleSeeder::class);
            $this->seed(RoleSeeder::class);
            $this->assertSame(2, User::count());
            foreach (['chief', 'doctor'] as $role) {
                $user = User::where('email', $role.'@hospital.ru')->firstOrFail();
                $this->assertSame($role, $user->role);
                $this->assertTrue(Hash::check('QA-fixture-password-123!', $user->password));
            }
        } finally {
            if ($previous === null) {
                unset($_ENV['DEMO_USER_PASSWORD']);
            } else {
                $_ENV['DEMO_USER_PASSWORD'] = $previous;
            }
        }
    }

    public function test_database_seed_does_not_create_an_extra_test_account(): void
    {
        $this->partialMock(RoleSeeder::class)->shouldReceive('run')->once();
        $this->seed(DatabaseSeeder::class);
        $this->assertSame(0, User::count());
    }
}
