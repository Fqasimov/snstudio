<?php

namespace App\Http\Controllers;

use App\Models\Setting;
use App\Models\Store;
use Illuminate\Http\Request;

class StoreController extends Controller
{
    public function index()
    {
        return view('stores.index', ['stores' => Store::withCount('shipments')->get(), 'seller' => Setting::seller()]);
    }

    private function rules(): array
    {
        return ['name' => 'required|string|max:80', 'city' => 'nullable|string', 'form' => 'required|in:freedom,ta,none',
            'brand_label' => 'nullable|string', 'legal_name' => 'nullable|string', 'inn' => 'nullable|digits_between:10,12',
            'kpp' => 'nullable|digits:9', 'address' => 'nullable|string', 'contract' => 'nullable|string'];
    }

    public function store(Request $r)
    {
        Store::create(array_map(fn ($v) => $v ?? '', $r->validate($this->rules())));

        return back()->with('toast', 'Магазин добавлен');
    }

    public function update(Request $r, Store $store)
    {
        $store->update(array_map(fn ($v) => $v ?? '', $r->validate($this->rules())));

        return back()->with('toast', "Магазин «{$store->name}» сохранён");
    }

    public function saveSettings(Request $r)
    {
        Setting::saveSeller($r->validate(['name' => 'required|string', 'inn' => 'required|digits_between:10,12', 'address' => 'required|string', 'signer' => 'required|string']));

        return back()->with('toast', 'Реквизиты продавца сохранены');
    }
}
