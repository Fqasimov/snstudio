<?php

namespace App\Http\Controllers;

use App\Models\MarkingCode;
use App\Models\Product;
use App\Services\Importer;
use Illuminate\Http\Request;

class CatalogController extends Controller
{
    public function index(Request $r)
    {
        $q = Product::query()->withCount(['codes as free_codes' => fn ($c) => $c->whereNull('shipment_item_id')]);
        if ($s = trim((string) $r->input('q'))) {
            $q->where(fn ($w) => $w->where('sku', 'like', "%$s%")->orWhere('name', 'like', "%$s%")->orWhere('gtin', 'like', "%$s%"));
        }
        match ($r->input('filter')) {
            'noprice' => $q->where('price', '<=', 0),
            'nogtin' => $q->where('gtin', ''),
            'incomplete' => $q->where(fn ($w) => $w->where('price', '<=', 0)->orWhere('tnved', '')->orWhere('composition', '')->orWhereNull('composition')->orWhere('freedom_tg', '')->orWhere('ta_group', '')),
            'codes' => $q->has('codes'),
            default => null,
        };

        return view('catalog.index', [
            'products' => $q->orderBy('sku')->paginate(50)->withQueryString(),
            'counts' => [
                'all' => Product::count(),
                'noprice' => Product::where('price', '<=', 0)->count(),
                'incomplete' => Product::where(fn ($w) => $w->where('price', '<=', 0)->orWhere('tnved', '')->orWhere('composition', '')->orWhereNull('composition')->orWhere('freedom_tg', '')->orWhere('ta_group', ''))->count(),
                'codes' => Product::has('codes')->count(),
            ],
        ]);
    }

    public function search(Request $r)
    {
        $s = trim((string) $r->input('q'));
        if (mb_strlen($s) < 2) return [];

        return Product::where('sku', 'like', "$s%")->orWhere('name', 'like', "%$s%")->orderBy('sku')->take(8)
            ->get(['id', 'sku', 'name', 'price', 'color_ru'])->map(fn ($p) => $p->only('id', 'sku', 'name', 'price', 'color_ru'));
    }

    public function edit(Product $product)
    {
        return view('catalog.edit', ['p' => $product]);
    }

    public function update(Request $r, Product $product)
    {
        $product->update($r->validate([
            'name' => 'required|string', 'upd_name' => 'nullable|string', 'price' => 'required|numeric|min:0', 'retail_price' => 'nullable|numeric|min:0',
            'color_ru' => 'nullable|string', 'color_en' => 'nullable|string', 'size' => 'nullable|string', 'ru_size' => 'nullable|string',
            'gender' => 'nullable|string', 'season' => 'nullable|string', 'composition' => 'nullable|string', 'tnved' => 'nullable|digits:10',
            'gtin' => 'nullable|string', 'barcode' => 'nullable|string', 'manufacturer' => 'nullable|string', 'manufacturer_address' => 'nullable|string',
            'country' => 'nullable|string', 'freedom_tg' => 'nullable|string', 'ta_category' => 'nullable|string', 'ta_group' => 'nullable|string',
        ]) + ['retail_price' => 0]);

        return redirect($r->input('back') ?: route('catalog.index'))->with('toast', "Товар {$product->sku} сохранён");
    }

    public function import(Request $r, Importer $imp)
    {
        $r->validate(['file' => 'required|file|max:20480']);
        $res = $imp->products($r->file('file')->getRealPath());

        return back()->with('toast', "Импорт: добавлено {$res['created']}, обновлено {$res['updated']}");
    }

    public function codes()
    {
        return view('catalog.codes', [
            'free' => MarkingCode::whereNull('shipment_item_id')->count(),
            'used' => MarkingCode::whereNotNull('shipment_item_id')->count(),
            'unmatched' => MarkingCode::whereNull('product_id')->count(),
            'latest' => MarkingCode::with('product')->latest('id')->take(40)->get(),
        ]);
    }

    public function importCodes(Request $r, Importer $imp)
    {
        $res = $r->hasFile('file') ? $imp->codesFromFile($r->file('file')->getRealPath()) : $imp->codes((string) $r->input('text'));

        return back()->with('toast', "Кодов добавлено: {$res['added']}".($res['dupes'] ? ", уже были: {$res['dupes']}" : '').($res['unmatched'] ? ", без товара: {$res['unmatched']}" : ''));
    }
}
