<?php

namespace App\Models;

use Illuminate\Database\Eloquent\Model;
use Illuminate\Database\Eloquent\Relations\HasMany;

class Product extends Model
{
    protected $guarded = ['id'];

    protected $casts = ['price' => 'float', 'retail_price' => 'float'];

    public function codes(): HasMany
    {
        return $this->hasMany(MarkingCode::class);
    }

    /** Line name as the stores expect it in УПД: "Юбка мини, 870100229-42 (Черный, 42)" */
    public function updLineName(): string
    {
        $base = $this->upd_name ?: $this->name;
        $detail = collect([$this->color_ru, $this->size])->filter()->implode(', ');

        return trim("{$base}, {$this->sku}".($detail ? " ({$detail})" : ''));
    }

    /** Fields a shipment needs; returns human-readable problems. */
    public function issues(?Store $store = null): array
    {
        $out = [];
        if ($this->price <= 0) $out[] = 'нет цены';
        if (! $this->gtin) $out[] = 'нет GTIN';
        if (! $this->tnved) $out[] = 'нет ТН ВЭД';
        if (! $this->composition) $out[] = 'нет состава';
        if ($store?->form === 'freedom' && ! $this->freedom_tg) $out[] = 'нет ТГ FREEDOM';
        if ($store?->form === 'ta' && ! $this->ta_group) $out[] = 'нет группы ТА';

        return $out;
    }
}
