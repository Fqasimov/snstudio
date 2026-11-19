@extends('layouts.app')
@section('title', $p->sku)
@section('content')
@php
    $groups = [
        'Основное' => [['name', 'Название', 'sm:col-span-2'], ['upd_name', 'Название для УПД (если отличается)', 'sm:col-span-2'], ['price', 'Цена для магазина, ₽'], ['retail_price', 'Розничная цена, ₽'],
                       ['color_ru', 'Цвет'], ['color_en', 'Цвет (англ.)'], ['size', 'Размер'], ['ru_size', 'Российский размер'], ['gender', 'Пол'], ['season', 'Сезон']],
        'Маркировка' => [['gtin', 'GTIN'], ['tnved', 'ТН ВЭД (10 цифр)'], ['barcode', 'Штрихкод магазина'], ['composition', 'Состав', 'sm:col-span-2'],
                         ['manufacturer', 'Производитель'], ['country', 'Страна'], ['manufacturer_address', 'Адрес производителя', 'sm:col-span-2']],
        'Формы магазинов' => [['freedom_tg', 'Товарная группа FREEDOM', 'sm:col-span-2'], ['ta_category', 'Категория ТА'], ['ta_group', 'Группа ТА']],
    ];
@endphp
<form method="POST" action="{{ route('catalog.update', $p) }}" class="max-w-3xl">
    @csrf @method('PUT')
    <input type="hidden" name="back" value="{{ request('back', route('catalog.index')) }}">
    <div class="rise flex items-end justify-between gap-3 mb-6">
        <div>
            <a href="{{ request('back', route('catalog.index')) }}" class="text-[13.5px] text-muted hover:text-ink">← Каталог</a>
            <h1 class="text-[24px] font-semibold tracking-tight mt-1 mono !text-[22px]">{{ $p->sku }}</h1>
            <div class="text-muted text-[13.5px]">В УПД: {{ $p->updLineName() }}</div>
        </div>
        <button class="btn btn-accent">Сохранить</button>
    </div>
    @foreach ($groups as $title => $fields)
        <section class="rise rise-{{ $loop->iteration }} card p-5 mb-4">
            <h2 class="font-semibold mb-4">{{ $title }}</h2>
            <div class="grid sm:grid-cols-2 gap-4">
                @foreach ($fields as $f)
                    <div class="{{ $f[2] ?? '' }}">
                        <label class="label" for="{{ $f[0] }}">{{ $f[1] }}</label>
                        <input id="{{ $f[0] }}" name="{{ $f[0] }}" value="{{ old($f[0], $p->{$f[0]}) }}" class="field {{ in_array($f[0], ['gtin', 'tnved', 'barcode']) ? 'mono' : '' }}"
                               @if(in_array($f[0], ['price', 'retail_price'])) type="number" step="0.01" min="0" @endif @if(in_array($f[0], ['name', 'price'])) required @endif>
                    </div>
                @endforeach
            </div>
        </section>
    @endforeach
    <div class="flex justify-end"><button class="btn btn-accent btn-lg">Сохранить</button></div>
</form>
@endsection
