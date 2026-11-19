<?php

namespace App\Models;

use Illuminate\Database\Eloquent\Model;

class Setting extends Model
{
    protected $primaryKey = 'key';
    public $incrementing = false;
    protected $keyType = 'string';
    public $timestamps = false;
    protected $guarded = [];

    /** Seller details (продавец); DB values override config/upd.php defaults. */
    public static function seller(): array
    {
        $saved = static::where('key', 'like', 'seller.%')->pluck('value', 'key');
        $out = config('upd.seller');
        foreach ($out as $k => $v) $out[$k] = $saved["seller.$k"] ?? $v;

        return $out;
    }

    public static function saveSeller(array $data): void
    {
        foreach (array_keys(config('upd.seller')) as $k) {
            static::updateOrCreate(['key' => "seller.$k"], ['value' => $data[$k] ?? '']);
        }
    }
}
