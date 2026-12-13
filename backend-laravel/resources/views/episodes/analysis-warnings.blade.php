@foreach(($episode->analysis_warnings ?? []) as $warning)
    @continue(in_array($warning, [
        'Оценка учитывает только однозначно проверяемые критерии.',
        'Проверка выполнена для взрослого пациента. Возраст не является обязательным полем.',
        'Часть фактов требует ручной проверки после сопоставления RuBERT, GLiNER и текста выписки.',
    ], true))
    <p class="text-amber-700 mb-2">{{ $warning }}</p>
@endforeach
