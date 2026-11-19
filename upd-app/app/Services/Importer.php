<?php

namespace App\Services;

use App\Models\MarkingCode;
use App\Models\Product;
use PhpOffice\PhpSpreadsheet\IOFactory;

/** Imports the client's existing spreadsheets so nobody retypes data. */
class Importer
{
    /**
     * Products from a FREEDOM-style spec («Поставка» tab, header row with «артикул» … «размер» …)
     * or a ТА spec. Columns are found by header names, so column order does not matter.
     */
    public function products(string $path): array
    {
        $created = $updated = 0;
        foreach (IOFactory::load($path)->getAllSheets() as $ws) {
            $rows = $ws->toArray(null, true, false, false);
            $h = null;
            foreach ($rows as $row) {
                $cells = array_map(fn ($v) => mb_strtolower(trim((string) $v)), $row);
                if ($h === null) {
                    if (in_array('артикул', $cells, true)) $h = $cells;
                    continue;
                }
                $get = function (string ...$names) use ($h, $row) {
                    foreach ($names as $n) {
                        foreach ($h as $i => $col) {
                            if ($col !== '' && str_starts_with($col, $n) && trim((string) ($row[$i] ?? '')) !== '') return trim((string) $row[$i]);
                        }
                    }

                    return null;
                };
                $art = $get('артикул');
                if (! $art) continue;
                $size = ShipmentParser::normSize((string) $get('размер'));
                $sku = str_contains($art, '-') ? $art : "{$art}-{$size}";
                [$article, $size] = array_pad(explode('-', $sku, 2), 2, '');
                $size = ShipmentParser::normSize($size);
                $sku = "{$article}-{$size}";

                $code = $get('баркод');
                $data = array_filter([
                    'article' => $article, 'size' => $size, 'name' => $get('наименование'),
                    'freedom_tg' => $get('1 признак тг'), 'ta_category' => $get('1 признак категории'), 'ta_group' => $get('2 признак тг'),
                    'gender' => $get('пол'), 'season' => in_array($get('сезон'), ['SS', 'FW', 'NOS']) ? null : $get('сезон'),
                    'composition' => $get('состав'), 'manufacturer' => $get('юр. лицо', 'юридическиое лицо', 'юридическое лицо'),
                    'manufacturer_address' => $get('юр. адрес', 'юридический адрес'), 'country' => $get('страна'),
                    'tnved' => $get('код тнвэд'), 'ru_size' => $get('соответствие'),
                    'price' => $this->num($get('базовая цена', 'розничная цена', 'закупочная')),
                    'retail_price' => $this->num($get('розничная', 'рекомендуемая')),
                    'gtin' => $code && str_starts_with($code, '46') ? $code : null,
                    'barcode' => $code && ! str_starts_with($code, '46') ? $code : null,
                ], fn ($v) => $v !== null && $v !== '' && $v !== 0.0);
                $color = $get('цвет');
                if ($color) $data[preg_match('/[a-z]/i', $color) ? 'color_en' : 'color_ru'] = $color;

                $p = Product::firstOrNew(['sku' => $sku]);
                $p->exists ? $updated++ : $created++;
                if (! $p->exists) $p->upd_name = $data['name'] ?? '';
                $p->fill($data)->save();
            }
        }

        return compact('created', 'updated');
    }

    /** Marking codes from any file/text: every DataMatrix code is recognised by its 01+GTIN prefix. */
    public function codes(string $text): array
    {
        preg_match_all('/01\d{14}21[^\s"\';,]{6,}/u', $text, $m);
        $added = $dupes = $unmatched = 0;
        $byGtin = Product::where('gtin', '!=', '')->pluck('id', 'gtin');
        foreach (array_unique($m[0]) as $full) {
            $kiz = mb_substr($full, 0, 31);
            if (MarkingCode::where('kiz', $kiz)->exists()) { $dupes++; continue; }
            $gtin = MarkingCode::gtinFrom($kiz);
            $pid = $byGtin[$gtin] ?? null;
            if (! $pid) $unmatched++;
            MarkingCode::create(['kiz' => $kiz, 'full' => mb_strlen($full) > 31 ? $full : null, 'gtin' => $gtin, 'product_id' => $pid]);
            $added++;
        }

        return compact('added', 'dupes', 'unmatched');
    }

    public function codesFromFile(string $path): array
    {
        $ext = strtolower(pathinfo($path, PATHINFO_EXTENSION));
        if (in_array($ext, ['xlsx', 'xls', 'ods'])) {
            $text = '';
            foreach (IOFactory::load($path)->getAllSheets() as $ws) {
                foreach ($ws->toArray(null, false, false, false) as $r) $text .= implode("\n", array_map('strval', $r))."\n";
            }

            return $this->codes($text);
        }

        return $this->codes(file_get_contents($path));
    }

    private function num(?string $v): ?float
    {
        if ($v === null) return null;
        $n = (float) str_replace([' ', "\u{a0}", ','], ['', '', '.'], $v);

        return $n > 0 ? $n : null;
    }
}
