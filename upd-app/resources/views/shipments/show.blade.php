@extends('layouts.app')
@section('title', 'Отгрузка №'.$s->number)
@section('content')
@php $ic = 'M12 4v11M7 10l5 5 5-5M5 20h14'; @endphp
<div class="rise flex flex-col sm:flex-row sm:items-end justify-between gap-3 mb-6">
    <div>
        <div class="eyebrow mb-1.5">{{ $s->store->name }} · {{ $s->store->city }} · {{ $s->date->format('d.m.Y') }}</div>
        <h1 class="text-[26px] font-semibold tracking-tight">Отгрузка №{{ $s->number }}</h1>
        <div class="text-muted text-[14px] mt-1">{{ $s->items->count() }} поз. · {{ $s->pieces() }} шт. · <span class="text-ink font-medium">{{ number_format($s->total(), 2, ',', ' ') }} ₽</span> · без НДС</div>
    </div>
    <div class="flex gap-2">
        <a href="{{ route('shipments.edit', $s) }}" class="btn">Изменить</a>
        <form method="POST" action="{{ route('shipments.destroy', $s) }}" onsubmit="return confirm('Удалить отгрузку №{{ $s->number }}? Коды маркировки освободятся.')">
            @csrf @method('DELETE')
            <button class="btn btn-ghost text-err">Удалить</button>
        </form>
    </div>
</div>

@if ($missing->isNotEmpty())
    <div class="rise card bg-warn-soft border-warn/20 text-warn px-4 py-3 mb-4 text-[14px]">
        <div class="font-medium mb-1">Не хватает кодов маркировки: {{ $missing->sum() }} шт.</div>
        <div class="text-[13px]">
            @foreach ($missing as $sku => $n)<span class="mono">{{ $sku }}</span> — {{ $n }}@if(!$loop->last), @endif @endforeach.
            Документы можно скачать и сейчас — после <a href="{{ route('codes.index') }}" class="underline">загрузки кодов</a> они подставятся автоматически.
        </div>
    </div>
@endif

<div class="rise rise-1 grid sm:grid-cols-2 {{ $s->store->form !== 'none' ? 'lg:grid-cols-5' : 'lg:grid-cols-4' }} gap-3 mb-6">
    <a href="{{ route('shipments.download', [$s, 'zip']) }}" class="card bg-ink text-white border-ink p-5 sm:col-span-2 lg:col-span-1 lg:row-span-1 flex flex-col justify-between gap-6 hover:bg-ink-2 transition-colors">
        <svg width="22" height="22" fill="none" stroke="currentColor" stroke-width="1.8" viewBox="0 0 24 24"><path d="{{ $ic }}"/></svg>
        <div><div class="font-semibold">Скачать всё (ZIP)</div><div class="text-white/60 text-[12.5px]">все файлы одним архивом</div></div>
    </a>
    @foreach (array_filter([
        ['upd', 'УПД, Excel', 'для печати и проверки'],
        ['xml', 'УПД, XML', 'загрузка в Диадок (формат 5.03)'],
        $s->store->form !== 'none' ? ['form', 'Форма '.$s->store->name, 'заполнена в шаблоне магазина'] : null,
        ['marking', 'Коды маркировки', 'список КИЗ по позициям'],
    ]) as [$t, $title, $sub])
        <a href="{{ route('shipments.download', [$s, $t]) }}" class="card p-5 flex flex-col justify-between gap-6 hover:border-ink-2/40 transition-colors">
            <svg width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.8" viewBox="0 0 24 24" class="text-muted"><path d="{{ $ic }}"/></svg>
            <div><div class="font-medium">{{ $title }}</div><div class="text-muted text-[12.5px]">{{ $sub }}</div></div>
        </a>
    @endforeach
</div>

<div class="rise rise-2 grid lg:grid-cols-3 gap-4">
    <div class="lg:col-span-2 card overflow-x-auto">
        <table class="table">
            <thead><tr><th>Товар</th><th class="text-right">Кол-во</th><th class="text-right">Цена</th><th class="text-right">Сумма</th><th class="text-right">КИЗ</th></tr></thead>
            <tbody>
            @foreach ($s->items as $i)
                <tr>
                    <td class="min-w-[240px]">{{ $i->product->updLineName() }}</td>
                    <td class="text-right">{{ $i->qty }}</td>
                    <td class="text-right whitespace-nowrap">{{ number_format($i->price, 2, ',', ' ') }}</td>
                    <td class="text-right whitespace-nowrap">{{ number_format($i->price * $i->qty, 2, ',', ' ') }}</td>
                    <td class="text-right"><span class="chip {{ $i->codes->count() >= $i->qty ? 'chip-ok' : 'chip-warn' }}">{{ $i->codes->count() }}/{{ $i->qty }}</span></td>
                </tr>
            @endforeach
            </tbody>
        </table>
    </div>
    <aside class="card p-5 text-[13.5px] leading-relaxed h-fit">
        <div class="font-semibold mb-3">Как загрузить в Диадок</div>
        <ol class="list-decimal pl-4 space-y-2 text-ink-2">
            <li>Скачайте <b>УПД, XML</b>.</li>
            <li>В Диадоке: <b>Документы → Загрузить</b> (или перетащите файл в окно).</li>
            <li>Проверьте покупателя, сумму и коды маркировки в карточке документа.</li>
            <li>Подпишите КЭП и отправьте магазину.</li>
            <li>Форму магазина отправьте вместе с поставкой, как обычно.</li>
        </ol>
        <p class="text-muted text-[12.5px] mt-3">Если Диадок не принял XML — откройте УПД в Excel, он совпадает с печатной формой.</p>
    </aside>
</div>
@endsection
