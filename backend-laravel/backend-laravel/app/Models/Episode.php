<?php

namespace App\Models;

use Illuminate\Database\Eloquent\Factories\HasFactory;
use Illuminate\Database\Eloquent\Model;
use Illuminate\Support\Facades\Storage;
use RuntimeException;

class Episode extends Model
{
    use HasFactory;

    protected $fillable = [
        'user_id',
        'filename',
        'file_path',
        'diagnosis_code',
        'quality_score',
        'extracted_facts',
        'check_results',
        'status',
        'analysis_id',
        'rules_version',
        'analysis_warnings',
        'requires_review',
        'failure_reason',
    ];

    protected function casts(): array
    {
        return [
            'extracted_facts' => 'array',
            'check_results' => 'array',
            'quality_score' => 'decimal:2',
            'analysis_warnings' => 'array',
            'requires_review' => 'boolean',
        ];
    }

    public function user()
    {
        return $this->belongsTo(User::class);
    }

    protected static function booted(): void
    {
        static::deleting(function (Episode $episode) {
            $disk = Storage::disk('local');
            if ($episode->file_path && $disk->exists($episode->file_path) && ! $disk->delete($episode->file_path)) {
                throw new RuntimeException('Не удалось удалить документ. Запись сохранена.');
            }
        });
    }
}
