<x-app-layout>
    <x-slot name="header"><h2 class="font-semibold text-xl text-gray-800 leading-tight">Синхронизация базы знаний</h2></x-slot>
    <div class="py-12"><div class="max-w-7xl mx-auto sm:px-6 lg:px-8 space-y-6">
        @if(session('success'))<p class="text-green-700">{{ session('success') }}</p>@endif
        @foreach($errors->all() as $error)<p class="text-red-700">{{ $error }}</p>@endforeach
        @if(auth()->user()->isAdmin())
        <section class="bg-white shadow-sm sm:rounded-lg p-6">
            <h3 class="text-lg font-medium mb-3">Импорт клинических рекомендаций</h3>
            <p class="text-sm text-gray-500 mb-3">Каталог и документы загружаются из API Минздрава. После загрузки система автоматически готовит критерии и публикует новую версию. Неоднозначные условия отображаются в отчёте как недостаточность данных.</p>
            <form method="POST" action="{{ route('knowledge.sync') }}" class="space-y-3">
                @csrf
                <label for="diagnosis-code" class="block text-sm">Код МКБ‑10 для импорта (необязательно)</label>
                <input id="diagnosis-code" name="diagnosis_code" value="{{ old('diagnosis_code') }}" placeholder="I50.0" maxlength="6" class="rounded border-gray-300">
                <button type="submit" class="px-4 py-2 bg-blue-600 text-white rounded">Синхронизировать</button>
            </form>
            @if($hasSources)
            <form method="POST" action="{{ route('knowledge.sync') }}" class="mt-4">
                @csrf
                <button type="submit" name="operation" value="rebuild" class="text-blue-700 underline">Подготовить критерии из сохранённых КР</button>
            </form>
            @else
                <p class="mt-4 text-sm text-gray-600">Сохранённых рекомендаций пока нет. После первой загрузки можно будет подготовить критерии без подключения к Минздраву.</p>
            @endif
        </section>
        @endif
        <section class="bg-white shadow-sm sm:rounded-lg p-6">
            <div class="flex justify-between mb-3"><h3 class="text-lg font-medium">Журнал синхронизаций</h3><a class="text-blue-600 text-sm" href="{{ route('knowledge.index') }}">Обновить</a></div>
            @forelse($runs as $run)
                @php $result = json_decode($run->result ?? '{}', true) ?? []; @endphp
                <details class="border-b py-3" @if($loop->first) open @endif>
                    <summary class="text-sm cursor-pointer">№ {{ $run->id }} · {{ $run->created_at }} · {{ $run->mode === 'rebuild' ? 'Подготовка сохранённых КР' : 'Импорт' }} · {{ ['pending'=>'В очереди','processing'=>'Выполняется','completed'=>'Завершено','partial'=>'Частичная ошибка','failed'=>'Ошибка'][$run->status] ?? $run->status }}</summary>
                    @if($run->diagnosis_code)<p class="text-sm mt-2">Отбор по МКБ‑10 {{ $run->diagnosis_code }}</p>@endif
                    @if($run->mode === 'official' && isset($result['catalog_total']))
                    <p class="text-sm mt-2">Записей в каталоге: {{ $result['catalog_total'] ?? '—' }} · Подходит для импорта: {{ $result['total'] ?? '—' }} · Вне выбранного охвата: {{ $result['catalog_skipped'] ?? '—' }}</p>
                    <p class="text-sm mt-2">Обработано {{ $result['processed'] ?? 0 }} / {{ $result['total'] ?? '—' }} · Импортировано {{ $result['imported'] ?? 0 }} · Без изменений {{ $result['unchanged'] ?? 0 }} · Пропущено {{ $result['skipped'] ?? 0 }} · Ошибок {{ $result['failed'] ?? 0 }}</p>
                    @endif
                    @if(isset($result['automatic_rules']))
                        <p class="text-sm mt-2">Критериев: {{ $result['automatic_rules']['rules'] }} · Однозначных схем: {{ $result['automatic_rules']['executable'] }} · Кодов МКБ: {{ $result['automatic_rules']['diagnoses'] }} · Версия {{ $result['automatic_rules']['version'] }}</p>
                    @endif
                    @if($run->mode === 'official' && !isset($result['catalog_total']) && str_starts_with($run->failure_reason ?? '', 'HTTPError: HTTP Error 503'))
                        <p class="text-sm mt-2 text-red-600">Каталог Минздрава временно недоступен (HTTP 503). Загрузка документов не началась. Повторите синхронизацию через 15 минут.</p>
                    @elseif($run->failure_reason)
                        <p class="text-sm mt-2 text-red-600">{{ $run->failure_reason }}</p>
                    @elseif($run->mode === 'official' && $run->status === 'processing' && !isset($result['catalog_total']))
                        <p class="text-sm mt-2">Получаем каталог Минздрава. При временной ошибке запрос повторится автоматически.</p>
                    @endif
                    @foreach($result['items'] ?? [] as $item)<p class="text-sm text-gray-500">{{ $item['id'] }} · {{ $item['status'] }} · {{ $item['message'] }}</p>@endforeach
                </details>
            @empty<p class="text-sm text-gray-500">Синхронизации ещё не выполнялись.</p>@endforelse
            <div class="mt-4">{{ $runs->links() }}</div>
            <a class="inline-block mt-4 text-blue-600 text-sm" href="{{ route('guidelines.index') }}">← Клинические рекомендации</a>
        </section>
    </div></div>
</x-app-layout>
