@if(!empty($analysisResult['allergy_conflicts']))
    <section class="mb-4">
        <h3 class="font-semibold">Совпадения с аллергоанамнезом</h3>
        <ul class="list-disc ml-5">
        @foreach($analysisResult['allergy_conflicts'] as $conflict)
            <li>
                <strong>{{ $conflict['medication'] }}</strong> · {{ match ($conflict['kind']) {
                    'confirmed_match' => 'Совпадение с указанным аллергеном',
                    'possible_match' => 'Возможное назначение',
                    default => 'Препарат из указанной группы',
                } }}
                @if($conflict['scope'])
                    · {{ $conflict['scope'] === 'inpatient_treatment' ? 'стационарное лечение' : 'назначения при выписке' }}
                @endif
                <div>Аллергоанамнез: «{{ $conflict['allergy_text'] }}»</div>
                @if($sourceRun)
                    @foreach(['allergy_pages'=>'Аллергоанамнез', 'medication_pages'=>'Препарат'] as $field => $label)
                        @foreach($conflict[$field] as $sourcePage)
                            <a class="text-blue-700 underline" href="{{ route('episodes.show', ['episode'=>$episode, 'run'=>$sourceRun->id, 'page'=>$sourcePage]) }}#episode-evidence">{{ $label }}, стр. {{ $sourcePage }}</a>
                        @endforeach
                    @endforeach
                @endif
            </li>
        @endforeach
        </ul>
    </section>
@endif
