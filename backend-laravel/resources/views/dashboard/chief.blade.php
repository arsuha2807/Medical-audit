<x-app-layout>
    <x-slot name="header">
        <h2 class="font-semibold text-xl text-gray-800 leading-tight">Панель Главного врача</h2>
    </x-slot>

    <div class="py-12">
        <div class="max-w-7xl mx-auto sm:px-6 lg:px-8">
            <div class="bg-white overflow-hidden shadow-sm sm:rounded-lg mb-6 p-6">
                <h3 class="text-lg font-medium mb-4">Статистика врачей</h3>
                <form method="GET" action="{{ route('dashboard.chief') }}" class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
                    <label class="text-sm text-gray-700">Врач
                        <select name="doctor_id" class="mt-1 block w-full border-gray-300 rounded-md shadow-sm">
                            <option value="">Все врачи</option>
                            @foreach($doctors as $doctor)
                                <option value="{{ $doctor->id }}" @selected((string) ($filters['doctor_id'] ?? '') === (string) $doctor->id)>{{ $doctor->name }}{{ $doctor->deleted_at ? ' (архив)' : '' }}</option>
                            @endforeach
                        </select>
                    </label>
                    <label class="text-sm text-gray-700">Дата загрузки с
                        <input type="date" name="from" value="{{ $filters['from'] ?? '' }}" class="mt-1 block w-full border-gray-300 rounded-md shadow-sm">
                    </label>
                    <label class="text-sm text-gray-700">Дата загрузки по
                        <input type="date" name="to" value="{{ $filters['to'] ?? '' }}" class="mt-1 block w-full border-gray-300 rounded-md shadow-sm">
                    </label>
                    <label class="text-sm text-gray-700">Диагноз МКБ-10
                        <input type="text" name="diagnosis" value="{{ $filters['diagnosis'] }}" placeholder="I50" class="mt-1 block w-full border-gray-300 rounded-md shadow-sm">
                    </label>
                    <div class="flex items-center gap-4">
                        <button type="submit" class="px-4 py-2 bg-blue-600 text-white rounded hover:bg-blue-700 transition">Применить</button>
                        <a href="{{ route('dashboard.chief') }}" class="text-indigo-600 hover:text-indigo-900">Сбросить</a>
                    </div>
                </form>
                @if($errors->any())
                    <div class="mt-4 p-3 bg-red-100 text-red-700 rounded text-sm">{{ $errors->first() }}</div>
                @endif
            </div>

            <section id="episode-results">
            <div class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4 mb-6">
                <div class="bg-white p-4 rounded shadow border-l-4 border-blue-500">
                    <div class="text-gray-500">Всего эпикризов</div>
                    <div class="text-2xl font-bold">{{ $summary['total'] }}</div>
                </div>
                <div class="bg-white p-4 rounded shadow border-l-4 border-green-500">
                    <div class="text-gray-500">Завершено проверок</div>
                    <div class="text-2xl font-bold text-green-600">{{ $summary['completed'] }}</div>
                </div>

                <div class="bg-white p-4 rounded shadow border-l-4 border-blue-500">
                    <div class="text-gray-500">Требуют экспертной оценки</div>
                    <div class="text-2xl font-bold">{{ $summary['review'] }}</div>
                </div>
            </div>

            <div class="bg-white overflow-hidden shadow-sm sm:rounded-lg mb-6 p-6">
                <h3 class="text-lg font-medium mb-4">Состояние проверок</h3>
                <div class="flex h-3 bg-gray-200 rounded-full overflow-hidden" role="img" aria-label="Завершено: {{ $summary['completed'] }}, в очереди или обработке: {{ $summary['pending'] }}, ошибки: {{ $summary['failed'] }}">
                    @if($summary['total'] > 0)
                        @foreach(['completed' => 'bg-green-500', 'pending' => 'bg-blue-500', 'failed' => 'bg-red-500'] as $status => $color)
                            <div class="{{ $color }}" style="width: {{ 100 * $summary[$status] / $summary['total'] }}%"></div>
                        @endforeach
                    @endif
                </div>
                <div class="flex flex-wrap gap-4 text-sm text-gray-600 mt-3">
                    <span>Завершено: {{ $summary['completed'] }}</span>
                    <span>В очереди / обработке: {{ $summary['pending'] }}</span>
                    <span>Ошибки: {{ $summary['failed'] }}</span>
                </div>
                <p class="text-xs text-gray-500 mt-3">Учитывается последнее состояние каждого эпикриза; повторные запуски не увеличивают число документов. Результаты оцениваются отдельно по каждому критерию.</p>
            </div>

            <h3 class="text-lg font-medium mb-4">Статистика по каждому врачу</h3>
            <div class="bg-white overflow-hidden shadow-sm sm:rounded-lg mb-6">
                <div class="overflow-x-auto">
                    <table class="min-w-full divide-y divide-gray-200">
                        <thead><tr>
                            @foreach(['Врач', 'Эпикризы', 'Завершено', 'В обработке / очереди', 'Ошибки', 'Экспертная оценка', 'Результаты'] as $heading)
                                <th class="px-4 py-3 text-left text-xs font-medium text-gray-500 uppercase">{{ $heading }}</th>
                            @endforeach
                        </tr></thead>
                        <tbody class="bg-white divide-y divide-gray-200">
                            @forelse($doctorsStats as $doctor)
                                <tr>
                                    <td class="px-4 py-4 font-medium">
                                        <a class="text-indigo-600 hover:text-indigo-900" href="{{ route('dashboard.chief', array_filter(array_merge($filters, ['doctor_id' => $doctor->id]))) }}">{{ $doctor->name }}</a>
                                        @if($doctor->deleted_at)<span class="text-xs text-gray-500"> (архив)</span>@endif
                                    </td>
                                    <td class="px-4 py-4">{{ $doctor->total }}</td>
                                    <td class="px-4 py-4">{{ $doctor->completed }}</td>
                                    <td class="px-4 py-4">{{ $doctor->pending }}</td>
                                    <td class="px-4 py-4">{{ $doctor->failed }}</td>
                                    <td class="px-4 py-4">{{ $doctor->review }}</td>
                                    <td class="px-4 py-4">
                                        <span class="text-sm text-gray-600">См. результаты по критериям</span>
                                    </td>
                                </tr>
                            @empty
                                <tr><td colspan="7" class="p-6 text-gray-500">Врачи не найдены.</td></tr>
                            @endforelse
                        </tbody>
                    </table>
                </div>
            </div>

            <h3 class="text-lg font-medium mb-4">Эпикризы врачей</h3>
            <div class="bg-white overflow-hidden shadow-sm sm:rounded-lg">
                <div class="p-6 text-gray-900">
                    <div class="overflow-x-auto">
                        <table class="min-w-full divide-y divide-gray-200">
                            <thead><tr>
                                @foreach(['Врач', 'Файл', 'Дата загрузки', 'Диагноз', 'Статус проверки', 'Действие'] as $heading)
                                    <th class="px-4 py-3 text-left text-xs font-medium text-gray-500 uppercase">{{ $heading }}</th>
                                @endforeach
                            </tr></thead>
                            <tbody class="bg-white divide-y divide-gray-200">
                                @forelse($episodes as $ep)
                                    <tr>
                                        <td class="px-4 py-4">{{ $ep->user->name }}</td>
                                        <td class="px-4 py-4">{{ $ep->filename }}</td>
                                        <td class="px-4 py-4 whitespace-nowrap">{{ $ep->created_at?->format('d.m.Y') }}</td>
                                        <td class="px-4 py-4">{{ $ep->diagnosis_code ?? '—' }}</td>
                                        <td class="px-4 py-4">
                                            <span @if($ep->status === 'pending') data-pending="{{ $ep->id }}" aria-live="polite" @endif class="px-2 inline-flex text-xs leading-5 font-semibold rounded-full {{ $ep->status === 'failed' ? 'bg-red-100 text-red-800' : ($ep->status !== 'completed' || $ep->quality_score === null ? 'bg-gray-100 text-gray-600' : 'bg-blue-100 text-blue-800') }}">
                                                {{ $ep->status === 'pending' ? 'В очереди' : ($ep->status === 'failed' ? 'Ошибка' : 'Обработан') }}
                                            </span>
                                        </td>
                                        <td class="px-4 py-4 text-sm font-medium"><a href="{{ route('episodes.show', $ep) }}" class="text-indigo-600 hover:text-indigo-900">Просмотр</a></td>
                                    </tr>
                                @empty
                                    <tr><td colspan="6" class="p-6 text-gray-500">Нет эпикризов по выбранным условиям.</td></tr>
                                @endforelse
                            </tbody>
                        </table>
                    </div>
                    <div class="mt-4">{{ $episodes->links() }}</div>
                </div>
            </div>
            </section>
            @include("episodes.poll")
        </div>
    </div>
</x-app-layout>
