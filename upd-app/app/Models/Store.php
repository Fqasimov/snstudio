<?php

namespace App\Models;

use Illuminate\Database\Eloquent\Model;
use Illuminate\Database\Eloquent\Relations\HasMany;

class Store extends Model
{
    protected $guarded = ['id'];

    public const FORMS = ['freedom' => 'Форма FREEDOM', 'ta' => 'Форма ТА (ценники)', 'none' => 'Без формы'];

    public function shipments(): HasMany
    {
        return $this->hasMany(Shipment::class);
    }
}
