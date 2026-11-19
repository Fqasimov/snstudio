<?php

namespace App\Models;

use Illuminate\Database\Eloquent\Model;
use Illuminate\Database\Eloquent\Relations\BelongsTo;

class MarkingCode extends Model
{
    protected $guarded = ['id'];

    public function product(): BelongsTo
    {
        return $this->belongsTo(Product::class);
    }

    /** GTIN-13 embedded in a DataMatrix code: 01 + GTIN-14 + 21 + serial. */
    public static function gtinFrom(string $code): string
    {
        return str_starts_with($code, '01') ? ltrim(substr($code, 2, 14), '0') : '';
    }
}
