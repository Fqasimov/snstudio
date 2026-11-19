@extends('layouts.app')
@section('title', 'Коды маркировки')
@section('content')
<div class="rise mb-6">
    <h1 class="text-[26px] font-semibold tracking-tight">Коды маркировки</h1>
    <p class="text-muted text-[14px]">КИЗ Честного ЗНАКа. Товар определяется автоматически по GTIN внутри кода, при создании отгрузки коды резервируются сами.</p>
</div>
<div class="rise rise-1 grid grid-cols-3 gap-3 mb-6">
    @foreach ([['Свободно', $free, 'text-ok'], ['В отгрузках', $used, ''], ['Без товара', $unmatched, $unmatched ? 'text-warn' : '']] as [$l, $v, $c])
        <div class="card px-4 py-4"><div class="text-[12.5px] text-muted">{{ $l }}</div><div class="text-[24px] font-semibold tracking-tight mt-1 {{ $c }}">{{ $v }}</div></div>
    @endforeach
</div>
<div class="rise rise-2 grid lg:grid-cols-5 gap-4">
    <form method="POST" action="{{ route('codes.import') }}" enctype="multipart/form-data" class="lg:col-span-2 card p-5 flex flex-col gap-3 h-fit" x-data="{ f: '' }">
        @csrf
        <div class="font-semibold">Добавить коды</div>
        <textarea name="text" rows="9" class="field mono text-[12px]" placeholder="Вставьте коды DataMatrix — по одному в строке или прямо куском текста/таблицы"></textarea>
        <label class="btn cursor-pointer">
            <span x-text="f || 'или выберите файл (xlsx, csv, txt)'"></span>
            <input type="file" name="file" class="hidden" @change="f = $event.target.files[0]?.name">
        </label>
        <button class="btn btn-accent">Загрузить коды</button>
    </form>
    <div class="lg:col-span-3 card overflow-x-auto">
        <div class="px-4 py-3 border-b border-line font-medium">Последние коды</div>
        <table class="table">
            <thead><tr><th>КИЗ</th><th>Товар</th><th>Статус</th></tr></thead>
            <tbody>
            @forelse ($latest as $c)
                <tr>
                    <td class="mono text-[11.5px] whitespace-nowrap">{{ $c->kiz }}</td>
                    <td class="mono">{{ $c->product?->sku ?? '—' }}</td>
                    <td>@if(!$c->product_id)<span class="chip chip-warn">нет товара</span>@elseif($c->shipment_item_id)<span class="chip chip-mute">в отгрузке</span>@else<span class="chip chip-ok">свободен</span>@endif</td>
                </tr>
            @empty
                <tr><td colspan="3" class="text-center text-muted py-10">Кодов пока нет</td></tr>
            @endforelse
            </tbody>
        </table>
    </div>
</div>
@endsection
