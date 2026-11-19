<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\Schema;

return new class extends Migration
{
    public function up(): void
    {
        Schema::create('products', function (Blueprint $t) {
            $t->id();
            $t->string('sku')->unique();          // артикул-размер, e.g. 870100229-42
            $t->string('article')->index();
            $t->string('size')->default('');
            $t->string('ru_size')->default('');
            $t->string('name')->default('');       // full name for store forms
            $t->string('upd_name')->default('');   // short name used in УПД line
            $t->string('color_ru')->default('');
            $t->string('color_en')->default('');
            $t->string('kind')->default('');       // product kind from Честный ЗНАК card
            $t->string('gender')->default('Женский');
            $t->string('season')->default('Всесезон');
            $t->string('brand')->default('SN Studio');
            $t->text('composition')->nullable();
            $t->string('manufacturer')->default('');
            $t->text('manufacturer_address')->nullable();
            $t->string('country')->default('Россия');
            $t->string('tnved')->default('');
            $t->string('gtin')->default('')->index();
            $t->string('barcode')->default('');
            $t->decimal('price', 12, 2)->default(0);        // цена в УПД
            $t->decimal('retail_price', 12, 2)->default(0); // розничная
            $t->string('freedom_tg')->default('');
            $t->string('marking_type')->default('Товары лёгкой промышленности и одежда');
            $t->string('ta_category')->default('Товары легкой промышленности');
            $t->string('ta_group')->default('');
            $t->timestamps();
        });

        Schema::create('stores', function (Blueprint $t) {
            $t->id();
            $t->string('name');
            $t->string('city')->default('');
            $t->string('form')->default('none'); // freedom | ta | none
            $t->string('brand_label')->default('SN Studio');
            $t->string('legal_name')->default('');
            $t->string('inn')->default('');
            $t->string('kpp')->default('');
            $t->text('address')->nullable();
            $t->string('contract')->default('');
            $t->timestamps();
        });

        Schema::create('shipments', function (Blueprint $t) {
            $t->id();
            $t->foreignId('store_id')->constrained();
            $t->string('number');
            $t->date('date');
            $t->string('status')->default('draft'); // draft | ready
            $t->text('note')->nullable();
            $t->timestamps();
        });

        Schema::create('shipment_items', function (Blueprint $t) {
            $t->id();
            $t->foreignId('shipment_id')->constrained()->cascadeOnDelete();
            $t->foreignId('product_id')->constrained();
            $t->unsignedInteger('qty');
            $t->decimal('price', 12, 2);
            $t->timestamps();
        });

        Schema::create('marking_codes', function (Blueprint $t) {
            $t->id();
            $t->string('kiz')->unique();          // 31-char code used in УПД
            $t->text('full')->nullable();         // full code with crypto tail
            $t->string('gtin')->default('')->index();
            $t->foreignId('product_id')->nullable()->constrained()->nullOnDelete();
            $t->foreignId('shipment_item_id')->nullable()->constrained()->nullOnDelete();
            $t->timestamps();
        });
    }

    public function down(): void
    {
        foreach (['marking_codes', 'shipment_items', 'shipments', 'stores', 'products'] as $t) {
            Schema::dropIfExists($t);
        }
    }
};
