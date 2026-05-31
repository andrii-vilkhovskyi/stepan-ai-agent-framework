---
name: phpunit-runner
description: Use when writing or running PHPUnit tests for Laravel / Eloquent code. Covers Feature, Unit, and HTTP tests under `tests/Feature/` and `tests/Unit/`, the standard `php artisan test --filter` workflow, and the Laravel-specific fakes (Bus, Queue, Event, Mail, Notification, Storage) and `RefreshDatabase` patterns.
---

# PHPUnit Runner Skill

Use for writing/running PHPUnit tests in Laravel/Eloquent code.

## Test layout

```
tests/
├── Feature/        # HTTP routes, console commands, end-to-end happy paths
├── Unit/           # Pure services, value objects, single-class behaviour
└── TestCase.php    # Base class — extends Illuminate\Foundation\Testing\TestCase
```

Mirror the namespace of the code under test: `app/Services/Foo` → `tests/Unit/Services/FooTest.php`.

## Unit test template

```php
<?php

declare(strict_types=1);

namespace Tests\Unit\Services;

use App\Services\{Name}Service;
use App\Repositories\{Name}RepositoryInterface;
use PHPUnit\Framework\MockObject\MockObject;
use Tests\TestCase;

final class {Name}ServiceTest extends TestCase
{
    private {Name}Service $service;
    private {Name}RepositoryInterface&MockObject $repo;

    protected function setUp(): void
    {
        parent::setUp();
        $this->repo    = $this->createMock({Name}RepositoryInterface::class);
        $this->service = new {Name}Service($this->repo);
    }

    public function test_{action}_{scenario}(): void
    {
        // Arrange
        $this->repo
            ->expects($this->once())
            ->method('findById')
            ->with(42)
            ->willReturn(/* ... */);

        // Act
        $result = $this->service->{action}(42);

        // Assert
        $this->assertSame(/* ... */, $result);
    }
}
```

## HTTP / Feature test template

```php
<?php

declare(strict_types=1);

namespace Tests\Feature\Api;

use App\Models\User;
use Illuminate\Foundation\Testing\RefreshDatabase;
use Tests\TestCase;

final class {Name}ControllerTest extends TestCase
{
    use RefreshDatabase;

    public function test_authenticated_user_can_create_{resource}(): void
    {
        $user = User::factory()->create();

        $response = $this->actingAs($user)
            ->postJson('/api/{resource}', [
                'name' => 'Example',
            ]);

        $response->assertCreated()
            ->assertJsonPath('data.name', 'Example');

        $this->assertDatabaseHas('{resource}', [
            'name'    => 'Example',
            'user_id' => $user->id,
        ]);
    }

    public function test_guest_is_rejected(): void
    {
        $this->postJson('/api/{resource}', ['name' => 'x'])
            ->assertUnauthorized();
    }
}
```

## Job / Queue test

```php
use Illuminate\Support\Facades\Queue;

public function test_dispatches_job_when_action_taken(): void
{
    Queue::fake();

    // Act
    $this->service->trigger();

    Queue::assertPushed({Name}Job::class, fn ($job) => $job->resourceId === 1);
}
```

## Event test

```php
use Illuminate\Support\Facades\Event;

public function test_fires_event(): void
{
    Event::fake();

    $this->service->handle($payload);

    Event::assertDispatched({Resource}Created::class);
}
```

## HTTP client test

```php
use Illuminate\Support\Facades\Http;

public function test_calls_external_api(): void
{
    Http::fake([
        'api.example.com/*' => Http::response(['ok' => true], 200),
    ]);

    $this->service->callOut();

    Http::assertSent(fn ($req) => $req->url() === 'https://api.example.com/v1/widgets');
}
```

## Time-sensitive test

```php
use Carbon\Carbon;

protected function setUp(): void
{
    parent::setUp();
    Carbon::setTestNow('2026-01-15 10:00:00');
}

protected function tearDown(): void
{
    Carbon::setTestNow(); // reset
    parent::tearDown();
}
```

## Running tests

```bash
# Full suite
docker compose exec php php artisan test

# Single test file
docker compose exec php php artisan test --filter={Name}ControllerTest

# Single test method
docker compose exec php php artisan test --filter={Name}ControllerTest::test_authenticated_user_can_create_widget

# Parallel
docker compose exec php php artisan test --parallel

# Quality gates
docker compose exec php vendor/bin/pint --test
docker compose exec php vendor/bin/phpstan analyse
```

## Key rules

- Use `RefreshDatabase` for any test that touches the DB. Never rely on
  state from previous tests.
- Use factories (`Model::factory()->create()`) — never `Model::create()`
  with hard-coded fixture data when a factory exists.
- One assertion concept per test method. Multiple `assert*` calls OK
  when they verify the same behaviour from different angles.
- Test method names: `test_{action}_{scenario}` (e.g.,
  `test_create_with_invalid_payload_returns_422`). Snake-case is
  Laravel-idiomatic; PascalCase also acceptable.
- Use `assertDatabaseHas` / `assertDatabaseMissing` for DB state. Use
  `assertJson*` family for HTTP shape. Don't introspect raw arrays
  unless really necessary.
- Fake external boundaries (`Queue`, `Event`, `Mail`, `Notification`,
  `Bus`, `Storage`, `Http`) — never hit real ones in tests.
- Never test private methods — test public behavior only.
- Use data providers for parametric tests: `#[DataProvider('provideScenarios')]`.
