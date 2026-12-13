@if($pageCount > 0 && $evidenceRun)
<details id="episode-evidence" class="my-4 border rounded p-4" @if(request()->has('page')) open @endif>
    <summary class="text-lg font-medium cursor-pointer">Эпикриз с подсветкой фрагментов</summary>
    <p class="text-sm text-gray-500 mt-2">Выберите выделенный фрагмент, чтобы увидеть исходный текст и результат сверки.</p>
    <p class="text-sm text-gray-500">Метод: {{ match ($proof['extraction_mode'] ?? '') { 'rubert_gliner' => 'RuBERT с перепроверкой GLiNER', 'hybrid' => 'GLiNER + словари', default => 'Словари / регулярные выражения' } }} · Источник диагноза: {{ match ($proof['diagnosis_source'] ?? null) { 'user' => 'указан пользователем', 'pdf' => 'PDF', default => '—' } }} · Запуск № {{ $evidenceRun->id }}</p>
    <div class="flex items-center gap-3 my-4 text-sm">
        @if($page > 1)<a class="text-blue-600" href="{{ route('episodes.show', ['episode'=>$episode, 'run'=>$evidenceRun->id, 'page'=>$page-1]) }}#episode-evidence">← Предыдущая</a>@endif
        <span>Страница {{ $page }} из {{ $pageCount }}</span>
        @if($page < $pageCount)<a class="text-blue-600" href="{{ route('episodes.show', ['episode'=>$episode, 'run'=>$evidenceRun->id, 'page'=>$page+1]) }}#episode-evidence">Следующая →</a>@endif
    </div>
    @php
        $byFact = [];
        $eventLabels = [];
        foreach ($proof['extracted_facts'] ?? [] as $event) {
            $action = !empty($event['cancelled']) ? 'Приём отменён' : (!empty($event['resumed']) ? 'Приём возобновлён' : '');
            if ($action) $eventLabels[$event['fact_id']] = trim($action.' '.($event['treatment_date'] ?? ''));
        }
        foreach ($proof['results'] ?? [] as $criterion) {
            foreach ($criterion['matched_fact_ids'] ?? [] as $factId) $byFact[$factId][] = $criterion;
        }
        $colors = ['COMPLIANT'=>'#16a34a','NON_COMPLIANT'=>'#dc2626','CATEGORY_MISSING_REQUIRED'=>'#dc2626','REVIEW_REQUIRED'=>'#ca8a04','NOT_APPLICABLE'=>'#64748b'];
    @endphp
    <div style="position:relative;max-width:900px;margin:auto;background:#fff" class="border">
        <img style="display:block;width:100%;height:auto" alt="Страница эпикриза {{ $page }}" src="{{ route('episodes.page', ['episode'=>$episode,'run'=>$evidenceRun->id,'page'=>$page]) }}" onerror="this.alt='Не удалось открыть страницу исходного PDF'">
        @foreach($proof['extracted_facts'] ?? [] as $fact)
            @php
                $factId = $fact['fact_id'] ?? '';
                $linked = $byFact[$factId] ?? [];
                $targets = array_filter($linked, fn ($criterion) => in_array($factId, $criterion['target_fact_ids'] ?? []));
                $statuses = array_unique(array_column($targets, 'status'));
                $color = count($statuses) > 1 ? '#ca8a04' : ($colors[$statuses[0] ?? ''] ?? '#2563eb');
                $tip = ($fact['fact_name'] ?? '').' — '.implode(', ', $fact['methods'] ?? []);
                if (isset($eventLabels[$factId])) {
                    $color = !empty($fact['cancelled']) ? '#475569' : '#0369a1';
                    $tip = $fact['fact_name'].' — '.$eventLabels[$factId];
                } else {
                    foreach($linked as $criterion) $tip .= "\n".($criterion['source_text'] ?? '');
                    if (!$linked) $tip .= "\nСвязанное правило отсутствует: это только извлечённый факт.";
                }
            @endphp
            @foreach($fact['boxes'] ?? [] as $box)
                @continue((int)($box['page'] ?? 0) !== $page || !$factId)
                <button type="button" class="med-proof-marker" aria-label="{{ $fact['fact_name'] }}" title="{{ $tip }}" data-proof="proof-{{ $factId }}" style="position:absolute;left:{{ 100*(float)$box['x'] }}%;top:{{ 100*(float)$box['y'] }}%;width:{{ 100*(float)$box['w'] }}%;height:{{ 100*(float)$box['h'] }}%;background:{{ $color }}40;outline:1px solid {{ $color }};cursor:pointer;"></button>
            @endforeach
        @endforeach
    </div>
    <div class="mt-4 border rounded p-4" aria-live="polite" id="proof-details">
        <p id="proof-placeholder" class="text-sm text-gray-500">Выберите выделенный фрагмент для просмотра источника и правила.</p>
        @foreach($proof['extracted_facts'] ?? [] as $fact)
            @php $factId = $fact['fact_id'] ?? ''; $linked = $byFact[$factId] ?? []; @endphp
            @continue(!$factId || !in_array($page, array_column($fact['boxes'] ?? [], 'page')))
            <section id="proof-{{ $factId }}" hidden class="med-proof-detail text-sm space-y-2">
                <h4 class="font-semibold">{{ $fact['fact_name'] }} · {{ $fact['fact_value'] ?? '' }} {{ $fact['fact_unit'] ?? '' }}</h4>
                <p>Фрагмент эпикриза: {{ $fact['evidence'] ?? '' }}</p>
                @if(isset($eventLabels[$factId]))
                    <strong>{{ $eventLabels[$factId] }}</strong>
                @endif
                @if(!empty($fact['cancelled']))
                    <p>Отмена учтена в истории лечения. Отдельная доза для сверки не создаётся.</p>
                @else
                @forelse($linked as $criterion)
                    @php $source = $ruleSources[($criterion['source_id'] ?? '').':'.($criterion['source_sha256'] ?? '')] ?? null; @endphp
                    <div class="border-t pt-2">
                        @if(!empty($criterion['treatment_history']) && !in_array($factId, $criterion['target_fact_ids'] ?? []))
                            <strong>Назначение до отмены</strong>
                            <p>{{ implode(' → ', $criterion['treatment_history']) }}</p>
                        @else
                        @include('episodes.criterion-result', ['criterion' => $criterion])
                        <p>{{ in_array($factId, $criterion['target_fact_ids'] ?? []) ? 'Проверяемая сущность' : 'Контекст условия правила' }}</p>
                        @if($source)<p>{{ $source->title }}</p>@endif
                        @if($source && $source->source_status === 'withdrawn')
                            <p class="text-amber-700">Источник больше не подтверждён как действующий. Это исторический результат, не актуальная проверка.</p>
                        @endif
                        @include('episodes.criterion-comparison', ['sourceRun' => $evidenceRun])
                        @endif
                    </div>
                @empty
                    <p class="text-gray-500">Связанное клиническое правило отсутствует. Распознавание не означает клиническую проверку.</p>
                @endforelse
                @endif
            </section>
        @endforeach
    </div>
    <script>
    (() => {
        const details = document.querySelectorAll('.med-proof-detail');
        const show = marker => {
            details.forEach(item => item.hidden = item.id !== marker.dataset.proof);
            document.getElementById('proof-placeholder').hidden = true;
        };
        document.querySelectorAll('.med-proof-marker').forEach(marker => {
            ['mouseenter', 'focus', 'click'].forEach(event => marker.addEventListener(event, () => show(marker)));
        });
    })();
    </script>
</details>
@elseif($episode->status === 'completed')
<p class="text-sm text-gray-500 mb-4">Для этого исторического результата координаты не сохранены. Повторный анализ создаст новую запись с подсветкой.</p>
@endif
