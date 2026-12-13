@php
    $resultSource = $ruleSources[($criterion['source_id'] ?? '').':'.($criterion['source_sha256'] ?? '')] ?? null;
    $scopeLabel = ['inpatient_treatment'=>'Стационарное лечение', 'discharge'=>'Назначения при выписке',
        'inpatient_exam'=>'Стационарные обследования'][$criterion['scope'] ?? ''] ?? null;
@endphp
@if($scopeLabel)<div>{{ $scopeLabel }}</div>@endif
@foreach($criterion['episode_pages'] ?? [] as $episodePage)
    @if($sourceRun ?? null)
        <a class="text-blue-700 underline" href="{{ route('episodes.show', ['episode'=>$episode, 'run'=>$sourceRun->id, 'page'=>$episodePage]) }}#episode-evidence">Эпикриз, стр. {{ $episodePage }}</a>
    @endif
@endforeach
@if(!empty($criterion['source_id']))
    <div>
        <a class="text-blue-700 underline" href="https://cr.minzdrav.gov.ru/preview-cr/{{ rawurlencode($criterion['source_id']) }}">Минздрав, КР {{ $criterion['source_id'] }}</a>
        @if($resultSource && preg_match('/^PDF page ([1-9][0-9]*)$/D', $criterion['source_locator'] ?? '', $sourcePage))
            · <a class="text-blue-700 underline" href="{{ route('guidelines.pdf', $resultSource->id) }}#page={{ $sourcePage[1] }}">КР, стр. {{ $sourcePage[1] }}</a>
        @elseif($resultSource && !empty($criterion['source_section_id']))
            · <a class="text-blue-700 underline" href="{{ route('guidelines.show', $resultSource->id) }}#guideline-section-{{ $criterion['source_section_id'] }}">Раздел КР</a>
        @elseif(!empty($criterion['source_locator']))
            · {{ $criterion['source_locator'] }}
        @endif
    </div>
@endif
