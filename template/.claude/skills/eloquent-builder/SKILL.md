---
name: eloquent-builder
description: Use when creating or modifying Eloquent models, relationships, migrations, factories, or seeders in a Laravel codebase. Provides templates for the standard `app/Models/`, `database/migrations/`, `database/factories/`, and `database/seeders/` layout used by Laravel 10/11/12.
---

# Eloquent Builder Skill

Use when creating/modifying Eloquent models, migrations, factories, or seeders.

## Model

```php
<?php

declare(strict_types=1);

namespace App\Models;

use Illuminate\Database\Eloquent\Factories\HasFactory;
use Illuminate\Database\Eloquent\Model;
use Illuminate\Database\Eloquent\Relations\BelongsTo;
use Illuminate\Database\Eloquent\Relations\HasMany;
use Illuminate\Database\Eloquent\SoftDeletes;

/**
 * @property int                          $id
 * @property string                       $name
 * @property \Illuminate\Support\Carbon   $created_at
 * @property \Illuminate\Support\Carbon   $updated_at
 * @property \Illuminate\Support\Carbon|null $deleted_at
 */
final class {Name} extends Model
{
    /** @use HasFactory<\Database\Factories\{Name}Factory> */
    use HasFactory;
    use SoftDeletes;

    /** @var list<string> */
    protected $fillable = ['name', 'user_id'];

    /** @return array<string, string> */
    protected function casts(): array
    {
        return [
            'metadata'   => 'array',
            'starts_at'  => 'datetime',
            'is_active'  => 'boolean',
        ];
    }

    /** @return BelongsTo<User, $this> */
    public function user(): BelongsTo
    {
        return $this->belongsTo(User::class);
    }

    /** @return HasMany<{Child}, $this> */
    public function items(): HasMany
    {
        return $this->hasMany({Child}::class);
    }

    // Local query scope
    public function scopeActive(\Illuminate\Database\Eloquent\Builder $query): void
    {
        $query->where('is_active', true);
    }
}
```

## Migration

```php
<?php

declare(strict_types=1);

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\Schema;

return new class extends Migration {
    public function up(): void
    {
        Schema::create('{table}', function (Blueprint $table): void {
            $table->id();
            $table->foreignId('user_id')->constrained()->cascadeOnDelete();
            $table->string('name');
            $table->json('metadata')->nullable();
            $table->boolean('is_active')->default(true);
            $table->timestamps();
            $table->softDeletes();

            $table->index(['user_id', 'is_active']);
        });
    }

    public function down(): void
    {
        Schema::dropIfExists('{table}');
    }
};
```

### Migration discipline

1. **One concern per migration.** Don't bundle unrelated schema changes.
2. **`down()` must reverse `up()` exactly** — drop FKs before columns,
   drop tables in dependency order.
3. **No raw `DEFAULT` for business values** — keep app-level defaults in
   the model or service. Only put DB defaults for purely structural
   columns (timestamps, soft-delete flags, audit columns).
4. **Foreign keys must be explicit** about cascade behavior:
   `->cascadeOnDelete()`, `->nullOnDelete()`, or `->restrictOnDelete()`.
   Never rely on the implicit default.
5. **Once merged, migrations are immutable.** Add a new migration to
   amend a column instead of editing the existing one.

## Factory

```php
<?php

declare(strict_types=1);

namespace Database\Factories;

use App\Models\{Name};
use App\Models\User;
use Illuminate\Database\Eloquent\Factories\Factory;

/** @extends Factory<{Name}> */
final class {Name}Factory extends Factory
{
    protected $model = {Name}::class;

    /** @return array<string, mixed> */
    public function definition(): array
    {
        return [
            'user_id'   => User::factory(),
            'name'      => fake()->words(asText: true),
            'metadata'  => [],
            'is_active' => true,
        ];
    }

    public function inactive(): static
    {
        return $this->state(fn () => ['is_active' => false]);
    }
}
```

## Seeder

```php
<?php

declare(strict_types=1);

namespace Database\Seeders;

use App\Models\{Name};
use Illuminate\Database\Seeder;

final class {Name}Seeder extends Seeder
{
    public function run(): void
    {
        {Name}::factory()->count(20)->create();
    }
}
```

## Query patterns

- Prefer `whereBelongsTo($model)` and relationship constraints over raw `where('foreign_id', $x->id)`.
- Use `with([...])` to eager-load — N+1 is the most common Eloquent perf bug.
- Wrap multi-step writes in `DB::transaction(fn () => ...)`.
- For batch updates use `Model::query()->where(...)->update([...])`, never
  `each` + `save()` in a loop.
