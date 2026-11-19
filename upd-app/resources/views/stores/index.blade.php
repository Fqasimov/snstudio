@extends('layouts.app')
@section('title', 'Магазины')
@section('content')
@php
    $fields = [['name', 'Название'], ['city', 'Город'], ['legal_name', 'Юр. лицо / ИП'], ['inn', 'ИНН'], ['kpp', 'КПП'], ['brand_label', 'Бренд в форме'], ['address', 'Адрес', 'sm:col-span-2'], ['contract', 'Договор (основание)', 'sm:col-span-2']];
@endphp
<div class="rise mb-6">
    <h1 class="text-[26px] font-semibold tracking-tight">Магазины и реквизиты</h1>
    <p class="text-muted text-[14px]">Эти данные попадают в УПД. Форма определяет, какой файл магазина собирается вместе с УПД.</p>
</div>

<div class="space-y-4 max-w-4xl">
@foreach ($stores as $st)
    <form method="POST" action="{{ route('stores.update', $st) }}" class="rise card p-5" x-data="{ open: {{ $loop->first ? 'true' : 'false' }} }">
        @csrf @method('PUT')
        <button type="button" class="w-full flex items-center justify-between gap-3 text-left" @click="open = !open">
            <div><span class="font-semibold">{{ $st->name }}</span> <span class="text-muted text-[13.5px]">· {{ $st->city }} · {{ \App\Models\Store::FORMS[$st->form] }} · отгрузок: {{ $st->shipments_count }}</span></div>
            <div class="flex items-center gap-2">
                @if (!$st->inn)<span class="chip chip-warn">нет ИНН</span>@endif
                <span class="text-muted" x-text="open ? '−' : '+'"></span>
            </div>
        </button>
        <div x-show="open" x-cloak class="grid sm:grid-cols-2 gap-4 mt-5">
            @foreach ($fields as $f)
                <div class="{{ $f[2] ?? '' }}"><label class="label">{{ $f[1] }}</label><input name="{{ $f[0] }}" value="{{ $st->{$f[0]} }}" class="field" @if($f[0]==='name') required @endif></div>
            @endforeach
            <div><label class="label">Форма магазина</label>
                <select name="form" class="field">@foreach (\App\Models\Store::FORMS as $k => $v)<option value="{{ $k }}" @selected($st->form === $k)>{{ $v }}</option>@endforeach</select></div>
            <div class="flex items-end justify-end"><button class="btn btn-primary">Сохранить</button></div>
        </div>
    </form>
@endforeach

    <form method="POST" action="{{ route('stores.store') }}" class="rise card p-5 border-dashed" x-data="{ open: false }">
        @csrf
        <button type="button" class="font-medium text-ink-2" @click="open = !open">+ Добавить магазин</button>
        <div x-show="open" x-cloak class="grid sm:grid-cols-2 gap-4 mt-5">
            @foreach ($fields as $f)
                <div class="{{ $f[2] ?? '' }}"><label class="label">{{ $f[1] }}</label><input name="{{ $f[0] }}" class="field" @if($f[0]==='name') required @endif></div>
            @endforeach
            <div><label class="label">Форма магазина</label>
                <select name="form" class="field">@foreach (\App\Models\Store::FORMS as $k => $v)<option value="{{ $k }}" @selected($k === 'none')>{{ $v }}</option>@endforeach</select></div>
            <div class="flex items-end justify-end"><button class="btn btn-primary">Добавить</button></div>
        </div>
    </form>

    <form method="POST" action="{{ route('settings.update') }}" class="rise card p-5">
        @csrf @method('PUT')
        <h2 class="font-semibold mb-1">Продавец</h2>
        <p class="text-muted text-[13px] mb-4">Печатается в каждом УПД. Без НДС.</p>
        <div class="grid sm:grid-cols-2 gap-4">
            <div><label class="label">Наименование</label><input name="name" value="{{ $seller['name'] }}" class="field" required></div>
            <div><label class="label">ИНН</label><input name="inn" value="{{ $seller['inn'] }}" class="field mono" required></div>
            <div class="sm:col-span-2"><label class="label">Адрес</label><input name="address" value="{{ $seller['address'] }}" class="field" required></div>
            <div><label class="label">Подписант (отгрузку разрешил/произвёл)</label><input name="signer" value="{{ $seller['signer'] }}" class="field" required></div>
            <div class="flex items-end justify-end"><button class="btn btn-primary">Сохранить</button></div>
        </div>
    </form>
</div>
@endsection
