@php
    $values = array_unique(array_map(
        fn ($value) => trim(preg_replace('/\b(?:present|uncertain|planned|negated|historical)\b/u', '', $value)),
        $criterion['actual_values'] ?? []
    ));
@endphp
@if($values)
    <div><strong>{{ match ($criterion['treatment_state'] ?? null) {
        'cancelled' => 'До отмены', 'resumed' => 'После возобновления', default => 'В эпикризе'
    } }}</strong> {{ implode(' · ', $values) }}</div>
@endif
@if(!empty($criterion['dosage']))
    <div><strong>Схема КР</strong> {{ $criterion['dosage'] }}</div>
@endif
@if(!empty($criterion['treatment_history']))
    <div><strong>Изменения лечения</strong> {{ implode(' → ', $criterion['treatment_history']) }}</div>
@endif
@if(!empty($criterion['reference_code']))
    <div><strong>Сопутствующий диагноз</strong> {{ $criterion['reference_code'] }}</div>
@endif
@if(!empty($criterion['table_comparisons']))
    <div><strong>{{ $criterion['table_title'] }}</strong></div>
    @foreach($criterion['table_comparisons'] as $comparison)
        <div>{{ $comparison }}</div>
    @endforeach
@endif
@if(!empty($criterion['dose_note']))
    <div>{{ $criterion['dose_note'] }}</div>
@endif
@if(!empty($criterion['dose_reference']) && preg_match('/^\s*(При\s+[^,.;]{1,125}?)(?=\s+для\b|\s+рекоменд\w*|,)/ui', $criterion['source_text'] ?? '', $condition))
    <div><strong>Условие КР</strong> {{ str_replace('**', '', $condition[1]) }}</div>
@endif
@if(!empty($criterion['explanation']))
    <div>{{ $criterion['explanation'] }}</div>
@endif
@include('episodes.criterion-sources')
@if(!empty($criterion['source_text']))
    @if($printReport ?? false)
        <div>{{ $criterion['source_text'] }}</div>
    @else
        <details class="mt-1 text-slate-600">
            <summary class="cursor-pointer">Текст и условия КР</summary>
            <p>{{ $criterion['source_text'] }}</p>
        </details>
    @endif
@endif
