@extends('layouts.app')
@section('title', 'Отгрузки')
@section('content')
<div class="rise flex items-end justify-between gap-3 mb-6">
    <h1 class="text-[26px] font-semibold tracking-tight">Отгрузки</h1>
    <a href="{{ route('shipments.create') }}" class="btn btn-accent">+ Новая отгрузка</a>
</div>
<div class="rise rise-1 card overflow-x-auto">
    @if ($shipments->isEmpty())
        <div class="px-5 py-14 text-center text-muted">Пока пусто. <a class="text-accent underline" href="{{ route('shipments.create') }}">Создать первую отгрузку</a></div>
    @else
    <table class="table">
        <thead><tr><th>№ УПД</th><th>Магазин</th><th>Дата</th><th class="text-right">Позиций</th><th class="text-right">Шт.</th><th class="text-right">Сумма, ₽</th><th></th></tr></thead>
        <tbody>
        @foreach ($shipments as $s)
            <tr class="row-link cursor-pointer" onclick="location='{{ route('shipments.show', $s) }}'">
                <td class="mono">{{ $s->number }}</td>
                <td><span class="font-medium">{{ $s->store->name }}</span> <span class="text-muted text-[12.5px]">{{ $s->store->city }}</span></td>
                <td class="text-muted">{{ $s->date->format('d.m.Y') }}</td>
                <td class="text-right">{{ $s->items->count() }}</td>
                <td class="text-right">{{ $s->pieces() }}</td>
                <td class="text-right font-medium">{{ number_format($s->total(), 2, ',', ' ') }}</td>
                <td class="text-right"><a href="{{ route('shipments.download', [$s, 'zip']) }}" onclick="event.stopPropagation()" class="btn h-8 px-2.5 text-[12.5px]">ZIP</a></td>
            </tr>
        @endforeach
        </tbody>
    </table>
    @endif
</div>
<div class="mt-4">{{ $shipments->links() }}</div>
@endsection
