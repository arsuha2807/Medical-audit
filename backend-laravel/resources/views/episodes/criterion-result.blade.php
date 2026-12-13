@php
    $labels = [];
    $status = $criterion['status'];
    $doseStatus = $criterion['dose_status'] ?? null;
    $match = $criterion['guideline_match'] ?? null;
    $exam = ($criterion['scope'] ?? null) === 'inpatient_exam';
    $state = $criterion['treatment_state'] ?? null;
    if ($state === 'cancelled') {
        $labels[] = ['Приём отменён', 'gray'];
    } elseif ($state === 'resumed') {
        $labels[] = ['Приём возобновлён после отмены', 'green'];
    }
    if (!empty($criterion['allergy_conflict'])) {
        $labels[] = ['Конфликт с аллергией', 'red'];
    } elseif ($state !== 'cancelled' && $status === 'COMPLIANT' && $doseStatus === null) {
        $labels[] = ['Соответствует КР', 'green'];
    } elseif ($status === 'NON_COMPLIANT' && $doseStatus === null) {
        $labels[] = ['Не соответствует КР', 'red'];
    } elseif ($status === 'CATEGORY_MISSING_REQUIRED') {
        $labels[] = ['Обязательное не подтверждено', 'red'];
    } elseif ($status === 'NOT_APPLICABLE') {
        $labels[] = ['Критерий не применим', 'gray'];
    }
    if ($state === 'cancelled') {
        $labels[] = ['Сверка относится к периоду до отмены', 'gray'];
    } elseif (!empty($criterion['table_comparisons'])) {
        $labels[] = ['Сравнение по этапам лечения', 'gray'];
    } elseif (!$exam && ($doseStatus !== null || $status === 'REVIEW_REQUIRED')) {
        if ($doseStatus === null && $match === 'RECOMMENDED') {
            $labels[] = ['Препарат указан в рекомендации', 'gray'];
        } elseif ($doseStatus === null && $match === 'MENTIONED') {
            $labels[] = ['Препарат упомянут в КР', 'gray'];
        }
        $labels[] = match ($doseStatus) {
            'COMPLIANT' => ['Дозировка соответствует КР', 'green'],
            'NON_COMPLIANT' => ['Дозировка не соответствует КР', 'red'],
            default => [match ($criterion['comparison_issue'] ?? null) {
                'SOURCE_DOSE_MISSING' => 'Доза в КР не указана',
                'DRUG_NOT_FOUND' => 'Препарат в КР не найден',
                'SOURCE_DOSE_UNRESOLVED' => 'В КР несколько условий дозирования',
                default => 'Дозировку не удалось сопоставить',
            }, 'amber'],
        };
    } elseif ($exam && $status === 'REVIEW_REQUIRED') {
        $labels[] = ['Критерий обследования не подтверждён', 'amber'];
    }
    if (!$labels) {
        $labels[] = ['Критерий не подтверждён', 'amber'];
    }
    $colors = ['green'=>['#ecfdf5','#166534'], 'red'=>['#fef2f2','#991b1b'],
        'amber'=>['#fffbeb','#92400e'], 'gray'=>['#f1f5f9','#475569']];
@endphp
@foreach($labels as [$label, $tone])
    <div style="margin-bottom:4px">
        <span style="display:inline-block;padding:3px 7px;border-radius:4px;font-size:12px;line-height:1.35;font-weight:600;background-color:{{ $colors[$tone][0] }};color:{{ $colors[$tone][1] }}">{{ $label }}</span>
    </div>
@endforeach
