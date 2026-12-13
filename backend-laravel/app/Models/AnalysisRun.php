<?php

namespace App\Models;

use Illuminate\Database\Eloquent\Model;

class AnalysisRun extends Model
{
    protected $fillable = ['episode_id', 'status', 'requested_diagnosis', 'rules_version', 'result', 'failure_reason'];

    protected function casts(): array
    {
        return ['result' => 'array'];
    }
}
