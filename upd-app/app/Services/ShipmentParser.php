<?php

namespace App\Services;

use App\Models\Product;
use App\Models\Store;
use PhpOffice\PhpSpreadsheet\IOFactory;

/**
 * Turns whatever the user pastes ("870100229-42 2", "870100229 42 x2", a column copied
 * from Excel, an uploaded .xlsx) into resolved shipment lines with validation.
 */
class ShipmentParser
{
    public static function normSize(string $s): string
    {
        return mb_strtoupper(str_replace(['Х', 'х'], 'X', trim($s)));
    }

    /** @return array<int, array{sku:string, qty:int, raw:string}> */
    public function parseText(string $text): array
    {
        $lines = [];
        foreach (preg_split('/\R/u', $text) as $raw) {
            $raw = trim($raw);
            if ($raw === '') continue;
            $t = preg_replace('/[;,\t]+/u', ' ', $raw);
            $t = preg_replace('/\s+[xх×]\s*(\d+)/iu', ' $1', $t);   // "x2" -> "2"
            $parts = preg_split('/\s+/u', trim($t));

            $sku = array_shift($parts);
            $qty = 1;
            if (! str_contains($sku, '-') && $parts) {
                $looksLikeSize = ! ctype_digit($parts[0]) || ((int) $parts[0] >= 38 && (int) $parts[0] <= 60);
                if (count($parts) >= 2 || $looksLikeSize) {
                    $sku .= '-'.array_shift($parts);                 // "870100229 42 2" / "150100233 S"
                }
            }
            if ($parts && preg_match('/^\d+$/', end($parts))) $qty = (int) end($parts);
            [$a, $s] = array_pad(explode('-', $sku, 2), 2, '');
            $lines[] = ['sku' => $a.($s !== '' ? '-'.self::normSize($s) : ''), 'qty' => max(1, $qty), 'raw' => $raw];
        }

        return $lines;
    }

    /** Reads an .xlsx/.csv: finds a column that looks like артикул-размер and a quantity column. */
    public function parseFile(string $path): array
    {
        $rows = IOFactory::load($path)->getActiveSheet()->toArray(null, true, false, false);
        $text = [];
        foreach ($rows as $r) {
            $cells = array_values(array_filter(array_map(fn ($v) => trim((string) $v), $r), fn ($v) => $v !== ''));
            $sku = collect($cells)->first(fn ($v) => preg_match('/^\d{5,}-[\wА-Яа-я]+$/u', $v));
            if (! $sku) continue;
            $qty = collect($cells)->first(fn ($v) => $v !== $sku && preg_match('/^\d{1,3}$/', $v)) ?? 1;
            $text[] = "$sku $qty";
        }

        return $this->parseText(implode("\n", $text));
    }

    /** Merge duplicates, attach products and per-line problems. */
    public function resolve(array $lines, ?Store $store = null): array
    {
        $merged = [];
        foreach ($lines as $l) {
            $merged[$l['sku']] = ($merged[$l['sku']] ?? 0) + $l['qty'];
        }
        $products = Product::whereIn('sku', array_keys($merged))->withCount(['codes as free_codes' => fn ($q) => $q->whereNull('shipment_item_id')])->get()->keyBy('sku');

        $out = [];
        foreach ($merged as $sku => $qty) {
            $p = $products[$sku] ?? null;
            $issues = $p ? $p->issues($store) : ['артикул не найден в каталоге'];
            $warnings = [];
            if ($p && $p->free_codes < $qty) $warnings[] = "кодов маркировки: {$p->free_codes} из {$qty}";
            $out[] = [
                'sku' => $sku, 'qty' => $qty, 'product_id' => $p?->id,
                'name' => $p?->updLineName() ?? $sku, 'price' => $p?->price ?? 0,
                'sum' => ($p?->price ?? 0) * $qty, 'issues' => $issues, 'warnings' => $warnings,
                'suggest' => $p ? null : Product::where('article', explode('-', $sku)[0])->pluck('sku')->take(8)->all(),
            ];
        }

        return $out;
    }
}
