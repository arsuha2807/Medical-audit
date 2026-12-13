<x-app-layout>
    <x-slot name="header">
        <h2 class="font-semibold text-xl text-gray-800 leading-tight">{{ $guideline->title }}</h2>
    </x-slot>

    <div class="py-12">
        <div class="max-w-7xl mx-auto sm:px-6 lg:px-8">
            <div class="bg-white overflow-hidden shadow-sm sm:rounded-lg p-6">
                <div class="mb-6 border-b pb-4">
                    <p class="text-sm text-gray-500">МКБ-10: <span class="font-bold text-black">{{ implode(', ', json_decode($guideline->icd_codes, true) ?? []) }}</span></p>
                    <p class="text-sm text-gray-500">Возрастная группа: {{ $guideline->age_group }}</p>
                    <p class="text-sm text-gray-500">КР №{{ $guideline->document_number }} · Редакция {{ $guideline->edition }} · Год утверждения: {{ $guideline->approval_year ?? 'не указан в источнике' }}</p>
                    @if($guideline->publication_date)<p class="text-sm text-gray-500">Опубликовано в рубрикаторе: {{ $guideline->publication_date }}</p>@endif
                    <a href="{{ $guideline->registry_url }}" class="mt-2 mr-4 inline-block text-sm text-blue-600 hover:underline" target="_blank" rel="noopener noreferrer">Карточка в рубрикаторе Минздрава ↗</a>
                    <a class="mt-2 inline-block text-sm text-blue-600 hover:text-blue-900 hover:underline" href="{{ $guideline->source_url }}" rel="noopener noreferrer" target="_blank">Официальный PDF Минздрава</a>
                    <a class="ml-4 text-sm text-blue-600 hover:underline" href="{{ route('guidelines.pdf', $guideline->id) }}" target="_blank" rel="noopener">Локальная версия PDF</a>
                    @if(!empty($document['attribute_extraction']['file_sha256']))
                        <a class="ml-4 text-sm text-blue-600 hover:underline" href="{{ route('guidelines.attributes', $guideline->id) }}">Скачать атрибуты КР (JSON)</a>
                    @endif
                </div>

                @if(session('success'))<p class="text-green-700">{{ session('success') }}</p>@endif
                @foreach($errors->all() as $error)<p class="text-red-700">{{ $error }}</p>@endforeach
                <div class="mb-6 border rounded p-4 text-sm">
                    <p>Рубрикатор Минздрава: {{ $guideline->official_current ? 'Редакция применяется' : 'Применимость редакции не подтверждена' }}. Последняя сверка: {{ $guideline->catalog_checked_at ?? '—' }}.</p>
                    <p>Извлечено положений: {{ count($automaticRules) }}. Версия обработки: {{ $guideline->compiler_version ?? 'обработка ещё не выполнялась' }}.</p>
                    @if(auth()->user()->isChief())
                    <form class="mt-2 space-y-2" method="POST" action="{{ route('guidelines.source-status', $guideline->id) }}">
                        @csrf @method('PATCH')
                        <select name="status" class="border-gray-300 rounded text-sm"><option value="active">Подтвердить актуальность</option><option value="withdrawn">Отозвана / не применяется</option><option value="unverified">Не подтверждена</option></select>
                        <label class="block"><input type="checkbox" name="confirm" value="1" required> Я проверил статус именно этой редакции на официальном источнике.</label>
                        <button class="px-4 py-2 bg-blue-600 text-white rounded">Сохранить статус</button>
                    </form>
                    @endif
                </div>
                @if($versions->isNotEmpty())
                <details class="mb-6 border rounded p-4 text-sm"><summary class="cursor-pointer font-medium">Другие редакции / версии файла ({{ $versions->count() }})</summary>
                    @foreach($versions as $version)<p class="mt-2"><a class="text-blue-600" href="{{ route('guidelines.show', $version->id) }}">{{ $version->source_id }} · {{ substr($version->sha256,0,12) }}</a> · {{ $version->imported_at }} · {{ $version->source_status }}</p>@endforeach
                    <p class="text-gray-500 mt-2">Наличие новой версии само по себе не подтверждает отзыв прежней. Содержание необходимо сопоставить по оригинальным PDF.</p>
                </details>
                @endif
                <section class="mb-6" aria-labelledby="guideline-document-title">
                    <h3 id="guideline-document-title" class="text-lg font-medium mb-2">Текст клинической рекомендации</h3>
                    <p class="text-sm text-gray-500 mb-4">Разделы официального документа. Схемы, иллюстрации и оригинальное оформление доступны в PDF. Текст документа не является набором утверждённых автоматических проверок.</p>
                    <details class="mb-4 border rounded p-4">
                        <summary class="font-medium cursor-pointer">Оригинал PDF</summary>
                        <a class="inline-block my-3 text-blue-600 hover:underline" href="{{ route('guidelines.pdf', $guideline->id) }}" target="_blank" rel="noopener">Открыть PDF в отдельной вкладке</a>
                        <iframe class="w-full border" style="height:700px" src="{{ route('guidelines.pdf', $guideline->id) }}" title="Оригинал {{ $guideline->title }}" loading="lazy"></iframe>
                    </details>
                    @forelse($sections as $section)
                        <details class="border-b py-3" id="guideline-section-{{ $loop->index }}">
                            <span id="guideline-section-{{ $section['id'] }}"></span>
                            <summary class="font-medium cursor-pointer">{{ $section['title'] }}</summary>
                            <div class="guideline-text text-sm mt-4 overflow-x-auto">{!! $section['html'] !!}</div>
                        </details>
                    @empty
                        <p class="text-sm text-gray-500">Структурированный текст ещё не загружен. Документ целиком доступен в PDF. Для получения разделов запустите синхронизацию.</p>
                    @endforelse
                </section>
                <details class="mb-6 border rounded p-4">
                    <summary class="font-medium cursor-pointer">Препараты в документе ({{ $drugGroups->count() }})</summary>
                    <p class="text-sm text-gray-500 my-3">Каждый препарат показан один раз. Внутри — полные текстовые блоки PDF и страницы, на которых они встречаются. Упоминание не означает назначение или обязательный критерий.</p>
                    @forelse($drugGroups as $drug => $mentions)
                        <details class="border-t py-3" data-drug-group>
                            <summary class="font-medium text-sm cursor-pointer">{{ $drug }} · фрагментов: {{ $mentions->count() }}</summary>
                            @foreach($mentions as $mention)
                                <div class="mt-3 text-sm">
                                    <p class="leading-relaxed">{{ $mention['text'] }}</p>
                                    <p class="mt-2 text-blue-600">Страницы PDF:
                                        @foreach($mention['pages'] as $page)
                                            <a class="underline mr-2" href="{{ route('guidelines.pdf', $guideline->id) }}#page={{ (int)$page }}" target="_blank" rel="noopener">{{ $page }}</a>
                                        @endforeach
                                    </p>
                                </div>
                            @endforeach
                        </details>
                    @empty
                        <p class="text-sm text-gray-500">Упоминания известных препаратов не найдены. Полный текст КР доступен выше.</p>
                    @endforelse
                </details>

                <details class="mt-6 border rounded p-4">
                    <summary class="font-medium cursor-pointer">Фрагменты с дозами без распознанного препарата ({{ count($unresolvedFragments) }})</summary>
                    @foreach($unresolvedFragments as $fragment)
                        <div class="mt-3 border-t pt-3 text-sm">
                            <a class="text-blue-600 underline" href="#guideline-section-{{ $fragment['section_id'] }}">{{ $fragment['section_title'] }}</a>
                            <p>{{ $fragment['attributes']['source_text'] }}</p>
                            <p class="text-amber-700">Наименование препарата требует уточнения. Фрагмент сохранён для дальнейшего разбора.</p>
                        </div>
                    @endforeach
                </details>
                @if(count($classifiedFragments))
                <details class="mt-6 border rounded p-4">
                    <summary class="font-medium cursor-pointer">Показатели, питание и другие числовые фрагменты ({{ count($classifiedFragments) }})</summary>
                    <p class="text-sm text-gray-500 mt-2">Сохранены отдельно от лекарственных доз. Годы, лабораторные показатели и объёмы органов не являются назначениями.</p>
                    @foreach($classifiedFragments as $fragment)
                        <div class="mt-3 border-t pt-3 text-sm">
                            <a class="text-blue-600 underline" href="#guideline-section-{{ $fragment['section_id'] }}">{{ $fragment['section_title'] }}</a>
                            <p>{{ $fragment['attributes']['source_text'] }}</p>
                        </div>
                    @endforeach
                </details>
                @endif
                <details class="mt-6 border rounded p-4">
                    <summary class="font-medium cursor-pointer">Извлечённые положения КР ({{ count($automaticRules) }})</summary>
                    <p class="text-sm text-gray-500 mt-2">Положения сгруппированы по названию. Извлечение атрибутов не подтверждает применимость назначения к конкретному пациенту.</p>
                    @forelse($automaticGroups as $name => $group)
                    <details class="mt-3 border-t pt-3">
                        <summary class="font-medium cursor-pointer">{{ $name }} · положений: {{ $group->count() }}</summary>
                    @foreach($group as $rule)
                        <div class="border-t mt-3 pt-3 text-sm space-y-2">
                            <p class="font-medium">{{ $rule['drug'] }} · {{ $rule['dosage'] ?: 'Схема требует уточнения' }}</p>
                            @if(!empty($rule['source_attributes']))
                                @php $attributes = $rule['source_attributes']; @endphp
                                <details class="border rounded p-3">
                                    <summary class="cursor-pointer">Извлечённые атрибуты источника</summary>
                                    <p class="mt-2">Группа: {{ $attributes['category'] }} · Обязательность: {{ match($attributes['required']) { true => 'указана в тексте', false => 'ограничение в тексте', default => 'не установлена' } }}</p>
                                    <p>Класс рекомендации: {{ $attributes['recommendation_class'] ?? 'не указан в фрагменте' }} · Уровень доказательств: {{ $attributes['evidence_level'] ?? 'не указан в фрагменте' }}</p>
                                    @if(!empty($attributes['european_class']))<p>Класс ЕОК: {{ $attributes['european_class'] }}</p>@endif
                                    @foreach($attributes['dosage'] as $dose)
                                        <p class="mt-2">{{ $dose['link_confirmed'] ? 'Доза препарата' : 'Доза в фрагменте, связь с препаратом не подтверждена' }}: {{ $dose['text'] }} · этап: {{ ['loading'=>'нагрузочная','initial'=>'начальная','target'=>'целевая','maintenance'=>'поддерживающая','maximum'=>'максимальная'][$dose['phase'] ?? ''] ?? 'не указан' }}
                                            @if($dose['frequency_low'] !== null) · {{ $dose['frequency_low'] }}–{{ $dose['frequency_high'] }} раз в сутки @endif
                                            @if(!empty($dose['interval_hours_low'])) · каждые {{ $dose['interval_hours_low'] }}–{{ $dose['interval_hours_high'] }} часов @endif
                                            @if(!empty($dose['schedule_text'])) · {{ implode('; ', $dose['schedule_text']) }} @endif
                                            @if($dose['column_header']) · столбец «{{ $dose['column_header'] }}» @endif
                                        </p>
                                    @endforeach
                                    @if(!empty($attributes['unassigned_dosage']))<p class="mt-2 text-amber-700">Дозы без однозначной связи с компонентом: {{ implode('; ', array_column($attributes['unassigned_dosage'], 'text')) }}.</p>@endif
                                    @if(!empty($attributes['measurements']))<p class="mt-2">Другие числовые данные: {{ implode('; ', array_column($attributes['measurements'], 'text')) }}.</p>@endif
                                    @if(!empty($attributes['context']))<p class="mt-2">Контекст источника: {{ implode(' · ', $attributes['context']) }}</p>@endif
                                    @foreach(['condition'=>'Условия', 'contraindication'=>'Противопоказания', 'alternatives'=>'Альтернативы', 'duration'=>'Длительность', 'issues'=>'Требует уточнения'] as $field => $label)
                                        @if(!empty($attributes[$field]))<p class="mt-2">{{ $label }}: {{ implode('; ', $attributes[$field]) }}</p>@endif
                                    @endforeach
                                </details>
                            @endif
                            @if(!$rule['dosage'] && !empty($rule['dose_candidates']))<p>Дозы в исходном фрагменте: {{ implode('; ', $rule['dose_candidates']) }}.</p>@endif
                            <p>{{ $rule['review_applicability'] ? $rule['preparation_note'] : 'Схема подготовлена для автоматического сравнения.' }}</p>
                            <p>{{ $rule['source_text'] }}</p>
                            <a class="text-blue-600 underline" href="#guideline-section-{{ $rule['source_section_id'] }}">{{ $rule['source_section'] }}</a>
                            @if(preg_match('/^PDF page ([1-9][0-9]*)$/', $rule['source_locator'], $pageMatch))
                                <a class="ml-3 text-blue-600 underline" target="_blank" rel="noopener" href="{{ route('guidelines.pdf', $guideline->id) }}#page={{ $pageMatch[1] }}">Страница PDF {{ $pageMatch[1] }}</a>
                            @endif
                        </div>
                    @endforeach
                    </details>
                    @empty
                        <p class="mt-3 text-sm text-gray-500">Автоматические критерии отсутствуют. Запустите синхронизацию или проверьте журнал обработки.</p>
                    @endforelse
                </details>
                @if($publications->isNotEmpty())
                <details class="mt-4 border rounded p-4 text-sm" open><summary class="font-medium cursor-pointer">История публикаций</summary>
                    @foreach($publications as $publication)<p class="mt-2">№ {{ $publication->id }} · {{ $publication->created_at }} · {{ $publication->status }} · {{ $publication->version ?? '' }} {{ $publication->failure_reason ?? '' }}</p>@endforeach
                </details>
                @endif
                @if($drafts->isNotEmpty())
                <details class="mt-6 border-t pt-4">
                    <summary class="text-lg font-medium cursor-pointer">Архив черновиков</summary>
                    <p class="mt-2 text-sm text-gray-500">Требуют проверки специалистом, в том числе применимости для взрослых. Не используются для анализа до утверждения.</p>
                    @forelse($drafts as $draft)
                        <section class="mt-4 border rounded p-4">
                            <h4 class="font-medium text-sm">Черновик № {{ $draft->id }} · {{ $draft->icd_code }}</h4>
                            <p class="text-xs text-gray-500 mt-1">Страницы {{ $draft->page_start }}–{{ $draft->page_end }} · {{ $draft->range_complete ? 'Диапазон обработан' : 'Обработка не завершена' }}</p>
                            @forelse(json_decode($draft->rules, true) ?? [] as $rule)
                                <div class="border-t mt-3 pt-3 text-sm">
                                    <p class="font-medium">{{ $rule['drug'] ?? '—' }} · {{ ($rule['category'] ?? '') === 'procedure' ? 'Обследование / процедура' : 'Препарат' }}</p>
                                    @if(!empty($rule['dosage'])) <p>Черновик дозировки: {{ $rule['dosage'] }}</p> @endif
                                    @if(!empty($rule['condition'])) <p>Условия: {{ $rule['condition'] }}</p> @endif
                                    @if(!empty($rule['contraindication'])) <p>Ограничения: {{ $rule['contraindication'] }}</p> @endif
                                    <p class="text-xs text-gray-500 mt-1">{{ $rule['source_locator'] ?? '' }} — {{ $rule['source_text'] ?? '' }}</p>
                                </div>
                            @empty
                                <p class="mt-3 text-sm text-gray-500">Кандидаты правил не выделены.</p>
                            @endforelse
                            <details class="mt-3 text-xs text-gray-500"><summary class="cursor-pointer">Сведения об обработке</summary>{{ $draft->model }} · {{ $draft->created_at }} · Запросов: {{ $draft->request_count }}</details>
                        </section>
                    @empty
                        <p class="mt-3 text-sm text-gray-500">Черновики ещё не сформированы.</p>
                    @endforelse
                    <div class="mt-4">{{ $drafts->links() }}</div>
                </details>
                @endif
                <details class="mt-4 text-xs text-gray-500"><summary class="cursor-pointer">Сведения об источнике</summary><p class="mt-2 break-all">SHA-256: {{ $guideline->sha256 }}</p><p>Загружено: {{ $guideline->imported_at }}</p></details>
                <div class="mt-6 pt-4 border-t">
                    <a href="{{ route('guidelines.index') }}" class="text-blue-600 hover:text-blue-800 font-medium">&larr; Вернуться к списку</a>
                </div>
            </div>
        </div>
    </div>
</x-app-layout>
