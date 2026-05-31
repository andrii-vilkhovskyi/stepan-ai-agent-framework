---
name: laravel-builder
description: Use when creating or modifying Laravel controllers, FormRequests, jobs, events, listeners, service providers, middleware, policies, API resources, or console commands. Provides templates for the standard `app/Http`, `app/Jobs`, `app/Events`, `app/Policies`, and `app/Console/Commands` layout used by Laravel 10/11/12.
---

# Laravel Builder Skill

Use when creating/modifying Laravel HTTP, queue, event, or console code.

## Layered structure

Default Laravel layout, with services kept thin and explicit:

- `app/Http/Controllers/` — thin controllers, single action preferred (`__invoke`).
- `app/Http/Requests/` — FormRequest classes for validation + authorization.
- `app/Http/Resources/` — API Resources (replace `->toArray()` at HTTP boundary).
- `app/Services/` — domain / use-case services. Controllers delegate here.
- `app/Jobs/` — queueable units of work.
- `app/Events/` + `app/Listeners/` — domain events + handlers.
- `app/Policies/` — authorization rules per Eloquent model.
- `app/Console/Commands/` — Artisan commands.

## Single-action Controller (API)

```php
<?php

declare(strict_types=1);

namespace App\Http\Controllers\Api;

use App\Http\Controllers\Controller;
use App\Http\Requests\{Name}Request;
use App\Http\Resources\{Name}Resource;
use App\Services\{Name}Service;
use Illuminate\Http\JsonResponse;

final class {Name}Controller extends Controller
{
    public function __construct(
        private readonly {Name}Service $service,
    ) {}

    public function __invoke({Name}Request $request): JsonResponse
    {
        $result = $this->service->handle($request->validated());

        return {Name}Resource::make($result)
            ->response()
            ->setStatusCode(201);
    }
}
```

## FormRequest

```php
<?php

declare(strict_types=1);

namespace App\Http\Requests;

use Illuminate\Foundation\Http\FormRequest;

final class {Name}Request extends FormRequest
{
    public function authorize(): bool
    {
        return $this->user()->can('{ability}', $this->route('{resource}'));
    }

    /** @return array<string, array<int, string>> */
    public function rules(): array
    {
        return [
            'name'  => ['required', 'string', 'max:255'],
            'email' => ['required', 'email', 'unique:users,email'],
        ];
    }
}
```

## API Resource

```php
<?php

declare(strict_types=1);

namespace App\Http\Resources;

use Illuminate\Http\Request;
use Illuminate\Http\Resources\Json\JsonResource;

/** @mixin \App\Models\{Name} */
final class {Name}Resource extends JsonResource
{
    /** @return array<string, mixed> */
    public function toArray(Request $request): array
    {
        return [
            'id'         => $this->id,
            'name'       => $this->name,
            'created_at' => $this->created_at?->toIso8601String(),
        ];
    }
}
```

## Service (use case)

```php
<?php

declare(strict_types=1);

namespace App\Services;

use App\Models\{Name};
use Illuminate\Support\Facades\DB;

final readonly class {Name}Service
{
    public function __construct() {}

    /** @param array<string, mixed> $data */
    public function handle(array $data): {Name}
    {
        return DB::transaction(function () use ($data): {Name} {
            return {Name}::create($data);
        });
    }
}
```

## Job (queued)

```php
<?php

declare(strict_types=1);

namespace App\Jobs;

use Illuminate\Bus\Queueable;
use Illuminate\Contracts\Queue\ShouldQueue;
use Illuminate\Foundation\Bus\Dispatchable;
use Illuminate\Queue\InteractsWithQueue;
use Illuminate\Queue\SerializesModels;

final class {Name}Job implements ShouldQueue
{
    use Dispatchable, InteractsWithQueue, Queueable, SerializesModels;

    public int $tries = 3;
    public int $backoff = 30;

    public function __construct(
        public readonly int $resourceId,
    ) {}

    public function handle(): void
    {
        // implementation
    }
}
```

## Event + Listener

```php
// app/Events/{Resource}Created.php — past-tense name
final class {Resource}Created
{
    public function __construct(public readonly int $id) {}
}

// app/Listeners/Send{Resource}Notification.php
final class Send{Resource}Notification
{
    public function handle({Resource}Created $event): void { /* ... */ }
}
```

Wire in `EventServiceProvider::$listen` (Laravel 10) or with `Event::listen()` /
attribute-based discovery (Laravel 11+).

## Policy

```php
<?php

declare(strict_types=1);

namespace App\Policies;

use App\Models\User;
use App\Models\{Name};

final class {Name}Policy
{
    public function view(User $user, {Name} $resource): bool
    {
        return $user->id === $resource->user_id;
    }

    public function update(User $user, {Name} $resource): bool
    {
        return $user->id === $resource->user_id;
    }
}
```

## Console command

```php
<?php

declare(strict_types=1);

namespace App\Console\Commands;

use Illuminate\Console\Command;

final class {Name}Command extends Command
{
    protected $signature   = 'app:{name} {--dry-run}';
    protected $description = 'One-line description of what this does.';

    public function handle(): int
    {
        // implementation
        return self::SUCCESS;
    }
}
```

## Routes

Keep route files thin. One controller per resource action when possible:

```php
// routes/api.php
Route::middleware('auth:sanctum')->group(function () {
    Route::post('/{resource}', \App\Http\Controllers\Api\{Name}Controller::class);
});
```
