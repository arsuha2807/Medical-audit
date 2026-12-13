<x-app-layout>
    <x-slot name="header">
        <h2 class="font-semibold text-xl text-gray-800 leading-tight">
            Результаты проверки: {{ $episode->filename }}
        </h2>
    </x-slot>

    <div class="py-12">
        <div class="max-w-7xl mx-auto sm:px-6 lg:px-8">
            
            <div class="bg-white overflow-hidden shadow-sm sm:rounded-lg p-6">
                
                <div class="flex justify-between items-center mb-6 border-b pb-4">
                    <div>
                        <p class="text-sm text-gray-500">Врач: {{ $episode->user->name }}</p>
                        <p class="text-sm text-gray-500">Основной диагноз: <span class="font-bold text-black">{{ $episode->diagnosis_code ?? '—' }}</span> {{ $proof['diagnosis_name'] ?? '' }}</p>
                        
                        @php
                            $statusMap = [
                                'completed' => 'Завершен',
                                'pending' => 'В очереди / обработке',
                                'failed' => 'Ошибка'
                            ];
                            $ruStatus = $statusMap[$episode->status] ?? $episode->status;
                        @endphp
                        <p class="text-sm text-gray-500" id="analysisStatus">Статус: {{ $ruStatus }}</p>
                        <p class="text-sm text-gray-500">Версия правил: {{ $episode->rules_version ?? "—" }}</p>
                    </div>
                </div>

                @if($errors->any())
                    <p class="text-red-700">{{ $errors->first() }}</p>
                @endif
                @if($episode->failure_reason)
                    <p class="text-red-700">{{ $episode->failure_reason }}</p>
                @endif
                @include('episodes.analysis-warnings')
                @if($episode->status === 'completed' && !$episode->check_results && str_starts_with($episode->diagnosis_code ?? '', 'I'))
                    <a class="block text-blue-600 hover:underline mb-3" href="{{ route('guidelines.index', ['code' => $episode->diagnosis_code]) }}">Открыть КР Минздрава для {{ $episode->diagnosis_code }}</a>
                @endif
                @if(in_array($episode->status, ['failed','completed'], true) && !$selectedRun)
                    @if((int) auth()->id() === (int) $episode->user_id)
                    <form method="POST" action="{{ route('episodes.retry', $episode) }}">
                        @csrf
                        @if(!$episode->diagnosis_code || ($proof['diagnosis_source'] ?? '') === 'user')
                        <label class="block text-sm mt-2">Подтвердить код основного диагноза, если он не распознан
                            <input name="diagnosis_code" value="{{ $episode->requested_diagnosis }}" placeholder="I50.0" class="block border-gray-300 rounded text-sm mt-1">
                        </label>
                        @endif
                        <button class="mt-2 mb-4 px-4 py-2 bg-blue-600 text-white rounded hover:bg-blue-700 transition">Повторить анализ</button>
                    </form>
                    @endif
                @endif
                @include('episodes.allergy-conflicts', ['analysisResult' => $proof, 'sourceRun' => $evidenceRun])
                <h3 class="text-lg font-medium mb-4">Сверка эпикриза с КР</h3>
                
                @if($episode->check_results)
                <div class="overflow-x-auto">
                    <table class="min-w-full divide-y divide-gray-200">
                        <thead>
                            <tr>
                                <th class="px-4 py-2 text-left text-xs font-medium text-gray-500 uppercase w-[25%]">Препарат или обследование</th>
                                <th class="px-4 py-2 text-left text-xs font-medium text-gray-500 uppercase w-[46%]">Эпикриз и КР</th>
                                <th class="px-4 py-2 text-left text-xs font-medium text-gray-500 uppercase w-[29%]">Итог сверки</th>
                            </tr>
                        </thead>
                        <tbody class="bg-white divide-y divide-gray-200">
                            
                            @foreach(($episode->check_results ?? []) as $result)
                                @if(isset($result['status']))
                                <tr>
                                    <td class="px-4 py-2 font-medium text-sm align-top">
                                        {{ $result['drug'] }}
                                    </td>
                                    <td class="px-4 py-2 text-sm text-gray-700 align-top space-y-0.5">
                                        @include('episodes.criterion-comparison', ['criterion' => $result, 'sourceRun' => $evidenceRun])
                                    </td>
                                    <td class="px-4 py-2 align-top">
                                        @include('episodes.criterion-result', ['criterion' => $result])
                                    </td>
                                </tr>
                                @endif
                            @endforeach

                        </tbody>
                    </table>
                </div>
                @else
                <p class="text-gray-500">{{ $episode->status === 'completed' ? 'Нет результатов сверки.' : 'Результаты пока недоступны.' }}</p>
                @endif

                @php
                    $targets = array_merge([], ...array_column($episode->check_results ?? [], 'matched_fact_ids'));
                    $unmatched = collect($episode->extracted_facts ?? [])->reject(fn ($fact) => !empty($fact['cancelled']) || in_array($fact['fact_id'] ?? null, $targets, true));
                @endphp
                @if($unmatched->isNotEmpty())
                    <details class="my-4" @if(!$episode->check_results) open @endif>
                        <summary class="cursor-pointer text-sm font-medium">Другие фрагменты эпикриза</summary>
                        <ul class="mt-2 ml-5 list-disc text-sm">
                            @foreach($unmatched as $fact)
                                <li><strong>{{ $fact['fact_name'] }}</strong> · {{ $fact['evidence'] ?? '—' }}</li>
                            @endforeach
                        </ul>
                    </details>
                @endif
                @include('episodes.evidence')
                
                @if($runs->isNotEmpty())
                    <details class="mt-6 pt-4 border-t">
                        <summary class="text-sm font-medium text-gray-700 cursor-pointer">История запусков ({{ $runs->count() }})</summary>
                        <div class="overflow-x-auto mt-3">
                            <table class="min-w-full divide-y divide-gray-200 text-sm">
                                <thead><tr class="text-left text-xs text-gray-500 uppercase">
                                    <th class="px-4 py-2">Дата</th><th class="px-4 py-2">Статус</th><th class="px-4 py-2">Версия правил</th>
                                </tr></thead>
                                <tbody class="divide-y divide-gray-200">
                                @foreach($runs as $run)
                                    <tr><td class="px-4 py-2 whitespace-nowrap">{{ $run->created_at->format('d.m.Y H:i') }}</td>
                                        <td class="px-4 py-2">{{ $statusMap[$run->status] ?? ($run->status === 'processing' ? 'В обработке' : $run->status) }}
                                            @if($run->status === 'completed') <a class="text-blue-600 ml-2" href="{{ route('episodes.show', ['episode'=>$episode,'run'=>$run->id]) }}">Просмотр</a> @endif
                                            @if($run->failure_reason)<p class="text-xs text-red-600">{{ $run->failure_reason }}</p>@endif
                                        </td><td class="px-4 py-2">{{ $run->rules_version ?? '—' }}</td></tr>
                                @endforeach
                                </tbody>
                            </table>
                        </div>
                    </details>
                @endif
                <div class="mt-6 pt-4 border-t flex justify-between items-center">
                    <a href="{{ url()->previous() }}" class="text-blue-600 hover:text-blue-800 font-medium">&larr; Вернуться назад</a>
                    
                    @if($episode->status === 'completed')
                    <a href="{{ route('episodes.export', ['episode'=>$episode, 'run'=>$selectedRun]) }}" class="text-sm text-blue-600 hover:text-blue-900 flex items-center gap-1 font-medium">
                        <svg xmlns="http://www.w3.org/2000/svg" class="h-4 w-4" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                            <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M4 16v1a3 3 0 003 3h10a3 3 0 003-3v-1m-4-4l-4 4m0 0l-4-4m4 4V4" />
                        </svg>
                        Скачать PDF-отчет
                    </a>
                    @elseif($episode->status === 'pending')
                        <a href="{{ route('episodes.show', $episode) }}" class="text-sm text-blue-600 hover:text-blue-900 font-medium">Обновить статус</a>
                    @endif
                </div>
            </div>
        </div>
    </div>
</x-app-layout>

@if($episode->status === 'pending')
<script>
    const timer = setInterval(async () => {
        try {
            const response = await fetch(@json(route('episodes.status', $episode)), {headers: {'Accept': 'application/json'}});
            if (!response.ok) return;
            const {status} = await response.json();
            if (status === 'processing') document.getElementById('analysisStatus').textContent = 'Статус: В обработке';
            if (['completed', 'failed'].includes(status)) {
                clearInterval(timer);
                location.reload();
            }
        } catch { /* The accepted job remains on the server. */ }
    }, 2000);
</script>
@endif
