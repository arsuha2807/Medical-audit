<?php

namespace App\Http\Controllers;

use App\Models\Episode;
use App\Services\EpisodeService;
use Barryvdh\DomPDF\Facade\Pdf;
use Illuminate\Http\Request;
use Illuminate\Support\Facades\Auth;
use Illuminate\Support\Facades\DB;
use Illuminate\Support\Facades\Storage;
use RuntimeException;

class EpisodeController extends Controller
{
    public function doctorIndex()
    {
        $myStats = Episode::where('user_id', Auth::id())
            ->where('status', 'completed')
            ->selectRaw('AVG(quality_score) as avg_score, COUNT(*) as total')->first();
        $episodes = Episode::where('user_id', Auth::id())->latest()->paginate(10);
        return view('dashboard.doctor', compact('episodes', 'myStats'));
    }

    public function chiefIndex()
    {
        abort_unless(Auth::user()->isChief(), 403);
        $doctorsStats = DB::table('episodes')->join('users', 'episodes.user_id', '=', 'users.id')
            ->where('episodes.status', 'completed')
            ->select('users.name', DB::raw('AVG(episodes.quality_score) as avg_score'), DB::raw('COUNT(episodes.id) as total'))
            ->groupBy('users.id', 'users.name')->orderBy('avg_score', 'desc')->get();
        $episodes = Episode::with('user')->latest()->paginate(15);
        return view('dashboard.chief', compact('doctorsStats', 'episodes'));
    }

    public function store(Request $request, EpisodeService $episodeService)
    {
        $request->validate([
            'files' => 'required|array|min:1|max:20',
            'files.*' => 'required|file|mimes:pdf|max:10240',
            'diagnosis_code' => ['nullable', 'string', 'regex:/^[A-Za-z]\\d{2}(?:\\.\\d{1,2})?$/'],
        ]);
        $successCount = 0;
        $errors = [];
        $diagnosis = $request->filled('diagnosis_code') ? strtoupper($request->input('diagnosis_code')) : null;
        foreach ($request->file('files') as $file) {
            try {
                $episodeService->analyze($file, (int) Auth::id(), $diagnosis);
                $successCount++;
            } catch (RuntimeException $error) {
                $errors[] = 'Ошибка в файле '.$file->getClientOriginalName().': '.$error->getMessage();
            }
        }
        $response = back()->with('success', 'Обработано файлов: '.count($request->file('files')).'. Успешно: '.$successCount.'. Ошибок: '.count($errors).'.');
        return $errors ? $response->withErrors($errors) : $response;
    }

    private function assertAccess(Episode $episode): void
    {
        abort_unless((int) Auth::id() === (int) $episode->user_id || Auth::user()->isChief(), 403);
    }

    public function show(Episode $episode)
    {
        $this->assertAccess($episode);
        return view('episodes.show', compact('episode'));
    }

    public function download(Episode $episode)
    {
        $this->assertAccess($episode);
        abort_unless($episode->file_path && Storage::disk('local')->exists($episode->file_path), 404);
        return Storage::disk('local')->download($episode->file_path, $episode->filename);
    }

    public function destroy(Episode $episode)
    {
        $this->assertAccess($episode);
        $episode->delete();
        return back()->with('success', 'Эпикриз успешно удалён.');
    }

    public function export(Episode $episode)
    {
        $this->assertAccess($episode);
        return Pdf::loadView('episodes.report', ['episode' => $episode])
            ->download('Otchet_'.($episode->diagnosis_code ?? 'unknown').'_'.date('d.m.Y').'.pdf');
    }
}
