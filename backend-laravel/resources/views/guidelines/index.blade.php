<x-app-layout>
    <x-slot name="header">
        <h2 class="font-semibold text-xl text-gray-800 leading-tight">Клинические рекомендации</h2>
    </x-slot>

    <div class="py-12">
        <div class="max-w-7xl mx-auto sm:px-6 lg:px-8">
            <div class="bg-white overflow-hidden shadow-sm sm:rounded-lg mb-6 p-6">
                @if(auth()->user()->isAdmin() || auth()->user()->isChief())
                    <a class="inline-block text-blue-600 text-sm mb-4" href="{{ route('knowledge.index') }}">Управление синхронизацией / журнал</a>
                @endif
                <h3 class="text-lg font-medium mb-4">Поиск по МКБ-10</h3>
                <form method="GET" action="{{ route('guidelines.index') }}">
                    <label for="code" class="block text-sm font-medium text-gray-700 mb-1">Код диагноза</label>
                    <div class="flex flex-wrap items-center gap-4">
                        <input id="code" name="code" value="{{ $code }}" placeholder="I50 или I50.0"
                               class="block w-full sm:w-64 text-sm border-gray-300 rounded-lg focus:border-indigo-300" autocomplete="off" maxlength="20" @if($searchError) aria-invalid="true" aria-describedby="code-error" @endif>
                        <button type="submit" class="px-4 py-2 bg-blue-600 text-white rounded hover:bg-blue-700 transition">Найти</button>
                        <a href="{{ route('guidelines.index') }}" class="text-sm text-blue-600 hover:text-blue-900">Сбросить</a>
                    </div>
                    @if($searchError)
                        <p id="code-error" role="alert" class="mt-2 text-sm text-red-600">{{ $searchError }}</p>
                    @endif
                </form>
                <p class="mt-3 text-sm text-gray-500">Болезни системы кровообращения (I00-I99), взрослые. Поиск по группе включает её подкатегории.</p>
            </div>

            <div class="bg-white overflow-hidden shadow-sm sm:rounded-lg">
                <div class="p-6 text-gray-900">
                    <h3 class="text-lg font-medium mb-4">Клинические рекомендации Минздрава</h3>
                    <p class="text-sm text-gray-500 mb-4">Загружено редакций: {{ $sourceCount }} · Кодов МКБ в документах: {{ $codeCount }}. Наличие кода в документе не означает готовность автоматических проверок.</p>
                    <div class="overflow-x-auto">
                        <table class="min-w-full divide-y divide-gray-200">
                            <thead><tr>
                                <th class="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase">МКБ-10</th>
                                <th class="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase">Наименование</th>
                                <th class="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase">Год утверждения / редакция</th>
                                <th class="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase">Действие</th>
                            </tr></thead>
                            <tbody class="bg-white divide-y divide-gray-200">
                            @forelse($guidelines as $item)
                                <tr>
                                    <td class="px-6 py-4 text-sm">{{ implode(', ', json_decode($item->icd_codes, true) ?? []) }}</td>
                                    <td class="px-6 py-4 text-sm font-medium">{{ $item->title }}</td>
                                    <td class="px-6 py-4 text-sm whitespace-nowrap">{{ $item->approval_year ?? 'Год не указан' }}<br>КР №{{ $item->document_number }} · редакция {{ $item->edition }}<br><span class="text-xs text-gray-500">{{ $item->official_current ? 'Применяется по данным Минздрава' : 'Актуальность не подтверждена' }}<br>Извлечено положений: {{ $item->prepared_count }}<br>Сверено: {{ $item->catalog_checked_at ?? '—' }}@if($item->source_status === 'withdrawn')<br>Отключена в системе@endif</span></td>
                                    <td class="px-6 py-4 text-sm whitespace-nowrap">
                                        <a href="{{ route('guidelines.show', $item->id) }}" class="text-indigo-600 hover:text-indigo-900">Просмотр</a>
                                        <br><a href="{{ $item->registry_url }}" target="_blank" rel="noopener noreferrer" class="text-blue-600 hover:underline">Карточка Минздрава ↗</a>
                                    </td>
                                </tr>
                            @empty
                                <tr><td colspan="4" class="px-6 py-6 text-center text-sm text-gray-500">
                                    @if($searchError)
                                        Уточните поисковый запрос.
                                    @elseif($code !== '')
                                        Для кода {{ $code }} импортированные рекомендации не найдены.
                                    @else
                                        Рекомендации ещё не загружены.
                                        @if(auth()->user()->isAdmin())
                                            <a class="text-blue-600 underline" href="{{ route('knowledge.index') }}">Запустить импорт I00-I99</a>.
                                        @else
                                            Обратитесь к администратору.
                                        @endif
                                    @endif
                                </td></tr>
                            @endforelse
                            </tbody>
                        </table>
                    </div>
                    <div class="mt-4">{{ $guidelines->links() }}</div>
                    <p class="mt-3 text-xs text-gray-500">Критерии готовятся автоматически при синхронизации. Применимость условий и полнота данных определяются для каждого эпикриза.</p>
                </div>
            </div>
        </div>
    </div>
</x-app-layout>
