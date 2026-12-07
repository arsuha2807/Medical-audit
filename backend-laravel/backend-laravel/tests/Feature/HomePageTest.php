<?php

namespace Tests\Feature;

use Tests\TestCase;

class HomePageTest extends TestCase
{
    public function test_guests_can_open_login_from_home(): void
    {
        $response = $this->get('/');

        $response->assertOk()->assertViewIs('auth.login');
    }
}
