@extends('layouts.app')
@section('title', 'Каталог')
@section('content')
<div class="rise flex flex-col sm:flex-row sm:items-end justify-between gap-3 mb-6">
    <div>
        <h1 class="text-[26px] font-semibold tracking-tight">Каталог</h1>
        <p class="text-muted text-[14px]">Карточки товаров Честного ЗНАКа: цены, ТН ВЭД, группы для форм магазинов.</p>
    </div>
    <form method="POST" action="{{ route('catalog.import') }}" enctype="multipart/form-data" x-data>
        @csrf
        <label class="btn cursor-pointer">
            Импорт из Excel
            <input type="file" name="file" accept=".xlsx,.xls" class="hidden" @change="$el.form.submit()">
        </label>
    </form>
</div>

<div class="rise rise-1 flex flex-col sm:flex-row gap-3 mb-4">
    <form class="flex-1" method="GET">
        <input type="hidden" name="filter" value="{{ request('filter') }}">
        <input name="q" value="{{ request('q') }}" class="field" placeholder="Поиск: артикул, название или GTIN">
    </form>
    <div class="flex gap-1.5 overflow-x-auto">
        @foreach (['' => ['Все', 'all'], 'noprice' => ['Без цены', 'noprice'], 'incomplete' => ['Неполные', 'incomplete'], 'codes' => ['С кодами', 'codes']] as $f => [$l, $c])
            <a href="{{ route('catalog.index', array_filter(['filter' => $f, 'q' => request('q')])) }}"
               class="btn h-10 {{ request('filter', '') === $f ? 'btn-primary' : '' }}">{{ $l }} <span class="opacity-60">{{ $counts[$c] }}</span></a>
        @endforeach
    </div>
</div>

<div class="rise rise-2 card overflow-x-auto">
    <table class="table">
        <thead><tr><th>Артикул</th><th>Название</th><th>Цвет</th><th>GTIN</th><th>ТН ВЭД</th><th class="text-right">Цена, ₽</th><th class="text-right">КИЗ</th></tr></thead>
        <tbody>
        @forelse ($products as $p)
            <tr class="row-link cursor-pointer" onclick="location='{{ route('catalog.edit', ['product' => $p, 'back' => request()->fullUrl()]) }}'">
                <td class="mono whitespace-nowrap">{{ $p->sku }}</td>
                <td class="min-w-[220px]">{{ $p->name }}</td>
                <td class="text-muted">{{ $p->color_ru }}</td>
                <td class="mono text-muted">{{ $p->gtin ?: '—' }}</td>
                <td class="mono {{ $p->tnved ? 'text-muted' : 'text-err' }}">{{ $p->tnved ?: 'нет' }}</td>
                <td class="text-right whitespace-nowrap">@if($p->price > 0){{ number_format($p->price, 2, ',', ' ') }}@else<span class="chip chip-err">нет</span>@endif</td>
                <td class="text-right">@if($p->free_codes)<span class="chip chip-ok">{{ $p->free_codes }}</span>@else<span class="text-muted">—</span>@endif</td>
            </tr>
        @empty
            <tr><td colspan="7" class="text-center text-muted py-10">Ничего не найдено</td></tr>
        @endforelse
        </tbody>
    </table>
</div>
<div class="mt-4">{{ $products->links() }}</div>
@endsection
