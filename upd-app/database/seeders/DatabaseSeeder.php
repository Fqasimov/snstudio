<?php

namespace Database\Seeders;

use App\Models\MarkingCode;
use App\Models\Product;
use App\Models\Store;
use Illuminate\Database\Seeder;

class DatabaseSeeder extends Seeder
{
    /** Real sample data from the client's files (see database/data/catalog.json). */
    public function run(): void
    {
        $data = json_decode(file_get_contents(database_path('data/catalog.json')), true);

        foreach (array_chunk($data['products'], 200) as $chunk) {
            Product::insert(array_map(fn ($p) => $p + ['created_at' => now(), 'updated_at' => now()], $chunk));
        }

        $ids = Product::pluck('id', 'sku');
        foreach ($data['codes'] as $c) {
            MarkingCode::firstOrCreate(['kiz' => $c['kiz']], [
                'full' => $c['full'] ?: null,
                'gtin' => MarkingCode::gtinFrom($c['kiz']),
                'product_id' => $ids[$c['sku']] ?? Product::where('gtin', MarkingCode::gtinFrom($c['kiz']))->value('id'),
            ]);
        }

        Store::create(['name' => 'FREEDOM', 'city' => 'Санкт-Петербург', 'form' => 'freedom', 'brand_label' => 'SNSTUDIO',
            'legal_name' => 'ООО «Фридом»', 'contract' => 'Договор реализации']);
        Store::create(['name' => 'ТА', 'city' => 'Москва', 'form' => 'ta', 'brand_label' => 'SN Studio',
            'legal_name' => '', 'contract' => 'Договор комиссии']);
        Store::create(['name' => 'THE BONCH', 'city' => 'Москва', 'form' => 'none', 'brand_label' => 'SN Studio',
            'legal_name' => 'Бонч-Бруевич Татьяна Антоновна', 'inn' => '770372222159',
            'address' => '125009, г. Москва, муниципальный округ Арбат, Большой Кисловский, д.5-7, стр.1, 2',
            'contract' => 'ДОГОВОР ПРОДАЖИ ТОВАРОВ В МАГАЗИНЕ «THE BONCH» № 1 от 03.09.2026']);
    }
}
