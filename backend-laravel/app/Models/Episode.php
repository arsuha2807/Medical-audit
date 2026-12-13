<?php

namespace App\Models;

use Illuminate\Database\Eloquent\Factories\HasFactory;
use Illuminate\Database\Eloquent\Model;
use Illuminate\Database\Eloquent\SoftDeletes;

class Episode extends Model
{
    use HasFactory, SoftDeletes;

    protected $fillable = [
        'user_id',
        'filename',
        'file_path', 'file_size', 'file_sha256', 'requested_diagnosis',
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

    public function runs()
    {
        return $this->hasMany(AnalysisRun::class);
    }

    public function user()
    {
        return $this->belongsTo(User::class)->withTrashed();
    }

}
