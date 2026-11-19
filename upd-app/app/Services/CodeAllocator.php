<?php

namespace App\Services;

use App\Models\MarkingCode;
use App\Models\Shipment;

/** Reserves free marking codes (КИЗ) for every piece in a shipment. */
class CodeAllocator
{
    /** @return array<string, int> sku => missing pieces */
    public function allocate(Shipment $shipment): array
    {
        $missing = [];
        foreach ($shipment->items()->with('product')->get() as $item) {
            $have = $item->codes()->count();
            $need = $item->qty - $have;
            if ($need > 0) {
                $free = MarkingCode::whereNull('shipment_item_id')->where('product_id', $item->product_id)->orderBy('id')->limit($need)->get();
                foreach ($free as $c) $c->update(['shipment_item_id' => $item->id]);
                if ($free->count() < $need) $missing[$item->product->sku] = $need - $free->count();
            } elseif ($need < 0) {
                $item->codes()->orderByDesc('id')->limit(-$need)->update(['shipment_item_id' => null]);
            }
        }

        return $missing;
    }

    public function release(Shipment $shipment): void
    {
        MarkingCode::whereIn('shipment_item_id', $shipment->items()->pluck('id'))->update(['shipment_item_id' => null]);
    }
}
