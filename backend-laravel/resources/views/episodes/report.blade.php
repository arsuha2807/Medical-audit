<!DOCTYPE html>
<html lang="ru">
<head>
    <meta charset="UTF-8">
    <title>Отчет проверки эпикриза</title>
    <style>
        body { font-family: DejaVu Sans, sans-serif; font-size: 12px; color: #333; }
        .header { text-align: center; margin-bottom: 20px; border-bottom: 2px solid #2563eb; padding-bottom: 10px; }
        .header h1 { color: #2563eb; margin: 0; font-size: 18px; }
        .info-grid { display: table; width: 100%; margin-bottom: 20px; }
        .info-row { display: table-row; }
        .info-cell { display: table-cell; padding: 5px; }
        .label { font-weight: bold; color: #555; }
        
        table { width: 100%; border-collapse: collapse; margin-top: 10px; }
        th { background-color: #f3f4f6; text-align: left; padding: 8px; font-size: 10px; text-transform: uppercase; border: 1px solid #ddd; }
        td { padding: 8px; border: 1px solid #ddd; vertical-align: top; }
        
        
        .footer { margin-top: 30px; text-align: center; font-size: 10px; color: #999; border-top: 1px solid #eee; padding-top: 10px; }
    </style>
</head>
<body>

    <div class="header">
        <h1>МедАудит: Отчет проверки качества</h1>
        <p>Файл: {{ $episode->filename }}</p>
    </div>

    <div class="info-grid">
        <div class="info-row">
            <div class="info-cell"><span class="label">Врач:</span> {{ $episode->user->name }}</div>
            <div class="info-cell"><span class="label">Диагноз:</span> {{ $episode->diagnosis_code ?? '—' }} {{ $reportRun?->result['diagnosis_name'] ?? '' }}</div>
        </div>
        <div class="info-row">
            <div class="info-cell"><span class="label">Дата проверки:</span> {{ ($reportRun?->updated_at ?? $episode->created_at)->format('d.m.Y H:i') }}</div>
            <div class="info-cell"><span class="label">Результаты по критериям:</span>
                <span style="font-size: 14px; font-weight: bold; color: #64748b">
                    {{ $episode->check_results ? 'Сверка с КР' : 'Оценка недоступна' }}
                </span>
            </div>
        </div>
    </div>

    <p>Автоматическая проверка не заменяет медицинскую экспертизу.</p>
    <p>Версия правил: {{ $episode->rules_version ?? "—" }}</p>
    @include('episodes.analysis-warnings')
    @include('episodes.allergy-conflicts', ['analysisResult' => $reportRun?->result ?? [], 'sourceRun' => $reportRun])
    @if($episode->check_results)
    <h3>Сверка эпикриза с КР</h3>
    <table>
        <thead>
            <tr>
                <th width="25%">Препарат или обследование</th>
                <th width="46%">Эпикриз и КР</th>
                <th width="29%">Итог сверки</th>
            </tr>
        </thead>
        <tbody>
            @foreach(($episode->check_results ?? []) as $result)
                @if(isset($result['status']))
                <tr>
                    <td>{{ $result['drug'] }}</td>
                    <td>
                        @include('episodes.criterion-comparison', ['criterion' => $result, 'sourceRun' => $reportRun, 'printReport' => true])
                    </td>
                    <td>
                        @include('episodes.criterion-result', ['criterion' => $result])
                    </td>
                </tr>
                @endif
            @endforeach
        </tbody>
    </table>
    @else
        <h3>Извлечённые данные</h3>
        <ul>
            @forelse($episode->extracted_facts ?? [] as $fact)
                <li>{{ $fact['fact_name'] }} {{ $fact['fact_value'] ?? '' }} {{ $fact['fact_unit'] ?? '' }} · {{ $fact['evidence'] ?? '' }}</li>
            @empty
                <li>Препараты и обследования не распознаны.</li>
            @endforelse
        </ul>
    @endif

    <div class="footer">
        Сформировано автоматически системой МедАудит<br>
        {{ date('Y') }}
    </div>

</body>
</html>
