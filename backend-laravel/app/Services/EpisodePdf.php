<?php

namespace App\Services;

use App\Models\Episode;
use Illuminate\Http\UploadedFile;
use Illuminate\Support\Facades\Storage;
use RuntimeException;

final class EpisodePdf
{
    public static function store(UploadedFile $file, string $sha256): string
    {
        $disk = Storage::disk('local');
        $key = 'epicrisis/'.$file->hashName().'.gz';
        $disk->makeDirectory('epicrisis');
        $target = $disk->path($key);
        $verified = false;
        try {
            $input = fopen($file->getPathname(), 'rb');
            $output = gzopen($target, 'wb1');
            if (!$input || !$output) {
                throw new RuntimeException('Не удалось открыть файл.');
            }
            try {
                while (!feof($input)) {
                    $chunk = fread($input, 65536);
                    if ($chunk === false || gzwrite($output, $chunk) !== strlen($chunk)) {
                        throw new RuntimeException('Ошибка записи архива.');
                    }
                }
            } finally {
                fclose($input);
                gzclose($output);
            }
            if (filesize($target) < $file->getSize() * 0.95
                && hash_file('sha256', 'compress.zlib://'.$target) === $sha256) {
                $verified = true;
                return $key;
            }
        } finally {
            if (!$verified && is_file($target)) {
                $disk->delete($key);
            }
        }
        return $file->store('epicrisis', 'local') ?: throw new RuntimeException('Ошибка записи PDF.');
    }

    /** Keep the returned handle alive until the consumer has finished reading its path. */
    public static function open(Episode $episode)
    {
        $path = Storage::disk('local')->path($episode->file_path);
        if (!is_file($path)) {
            throw new RuntimeException('Исходный файл отсутствует.');
        }
        if (str_ends_with($path, '.gz')) {
            $input = fopen('compress.zlib://'.$path, 'rb');
            $pdf = tmpfile();
            if (!$input || !$pdf || !$episode->file_size || !$episode->file_sha256
                || stream_copy_to_stream($input, $pdf, $episode->file_size + 1) !== (int) $episode->file_size) {
                throw new RuntimeException('Ошибка распаковки PDF.');
            }
            fclose($input);
            rewind($pdf);
        } else {
            $pdf = fopen($path, 'rb');
        }
        if (!$pdf || ($episode->file_sha256 && hash_file('sha256', stream_get_meta_data($pdf)['uri']) !== $episode->file_sha256)) {
            throw new RuntimeException('Исходный файл повреждён.');
        }
        return $pdf;
    }
}
