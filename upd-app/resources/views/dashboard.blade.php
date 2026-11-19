@extends('layouts.app')
@section('title', 'Обзор')
@section('content')
<div class="rise flex flex-col sm:flex-row sm:items-end justify-between gap-4 mb-8">
    <div>
        <div class="eyebrow mb-2">SN Studio · комиссионные отгрузки</div>
        <h1 class="text-[28px] sm:text-[32px] font-semibold tracking-tight leading-tight">УПД за 5 минут вместо 3 часов</h1>
    </div>
    <a href="{{ route('shipments.create') }}" class="btn btn-accent btn-lg">
        <svg width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path d="M12 5v14M5 12h14"/></svg>
        Новая отгрузка
    </a>
</div>

<div class="rise rise-1 grid grid-cols-2 lg:grid-cols-4 gap-3 mb-8">
    @foreach ([['Товаров в каталоге', number_format($stats['products'], 0, ',', ' ')], ['Свободных КИЗ', $stats['freeCodes']], ['Отгрузок всего', $stats['shipments']], ['Отгружено за месяц, ₽', number_format($stats['month'], 0, ',', ' ')]] as [$l, $v])
        <div class="card px-4 py-4">
            <div class="text-[12.5px] text-muted">{{ $l }}</div>
            <div class="text-[24px] font-semibold tracking-tight mt-1">{{ $v }}</div>
        </div>
    @endforeach
</div>

<div class="rise rise-2 grid lg:grid-cols-3 gap-3 mb-10">
    @foreach ([
        ['1', 'Вставьте артикулы', 'Строки вида «870100229-42 2» из любой таблицы или загрузите xlsx. Приложение само найдёт товары, цены и проверит данные.'],
        ['2', 'Проверьте таблицу', 'Сразу видно, чего не хватает: цены, ТН ВЭД, кодов маркировки. Цену можно поправить прямо в строке.'],
        ['3', 'Скачайте документы', 'УПД (xlsx и XML для Диадока), форма магазина и список КИЗ — одним архивом.'],
    ] as [$n, $t, $d])
        <div class="card px-5 py-5">
            <div class="size-7 rounded-full bg-accent-soft text-accent grid place-items-center text-[13px] font-semibold mb-3">{{ $n }}</div>
            <div class="font-medium mb-1">{{ $t }}</div>
            <p class="text-[13.5px] text-muted leading-relaxed">{{ $d }}</p>
        </div>
    @endforeach
</div>

<div class="rise rise-3 grid lg:grid-cols-3 gap-6">
    <section class="lg:col-span-2">
        <div class="flex items-center justify-between mb-3">
            <h2 class="font-semibold">Последние отгрузки</h2>
            <a href="{{ route('shipments.index') }}" class="text-[13.5px] text-muted hover:text-ink">Все →</a>
        </div>
        <div class="card overflow-x-auto">
            @if ($recent->isEmpty())
                <div class="px-5 py-10 text-center text-muted text-[14px]">Отгрузок пока нет. Создайте первую — это займёт пару минут.</div>
            @else
                <table class="table">
                    <thead><tr><th>№</th><th>Магазин</th><th>Дата</th><th class="text-right">Шт.</th><th class="text-right">Сумма, ₽</th></tr></thead>
                    <tbody>
                    @foreach ($recent as $s)
                        <tr class="row-link cursor-pointer" onclick="location='{{ route('shipments.show', $s) }}'">
                            <td class="mono">{{ $s->number }}</td><td>{{ $s->store->name }}</td><td class="text-muted">{{ $s->date->format('d.m.Y') }}</td>
                            <td class="text-right">{{ $s->pieces() }}</td><td class="text-right">{{ number_format($s->total(), 2, ',', ' ') }}</td>
                        </tr>
                    @endforeach
                    </tbody>
                </table>
            @endif
        </div>
    </section>
    <section>
        <div class="flex items-center justify-between mb-3">
            <h2 class="font-semibold">Магазины</h2>
            <a href="{{ route('stores.index') }}" class="text-[13.5px] text-muted hover:text-ink">Настроить →</a>
        </div>
        <div class="card divide-y divide-line">
            @foreach ($stores as $st)
                <div class="px-4 py-3 flex items-center justify-between gap-3">
                    <div><div class="font-medium">{{ $st->name }}</div><div class="text-[12.5px] text-muted">{{ $st->city }} · {{ \App\Models\Store::FORMS[$st->form] }}</div></div>
                    <span class="chip chip-mute">{{ $st->shipments_count }}</span>
                </div>
            @endforeach
        </div>
    </section>
</div>
@endsection
