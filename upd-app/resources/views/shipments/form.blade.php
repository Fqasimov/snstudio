@extends('layouts.app')
@section('title', $shipment ? 'Отгрузка №'.$shipment->number : 'Новая отгрузка')
@section('content')
@php
    $init = [
        'text' => is_string($lines) ? $lines : '',
        'store' => (string) old('store_id', $shipment?->store_id ?? $stores->first()?->id),
        'prices' => $prices ?? (object) [],
        'previewUrl' => route('shipments.preview'),
        'parseUrl' => route('shipments.parseFile'),
        'searchUrl' => route('catalog.search'),
    ];
@endphp
<form method="POST" action="{{ $shipment ? route('shipments.update', $shipment) : route('shipments.store') }}"
      x-data="shipmentForm(@js($init))" x-init="init()" @submit="onSubmit($event)">
    @csrf
    @if ($shipment) @method('PUT') @endif

    <div class="rise flex flex-col sm:flex-row sm:items-end justify-between gap-3 mb-6">
        <div>
            <div class="eyebrow mb-1.5">{{ $shipment ? 'Редактирование' : 'Шаг 1 из 2' }}</div>
            <h1 class="text-[26px] font-semibold tracking-tight">{{ $shipment ? 'Отгрузка №'.$shipment->number : 'Новая отгрузка' }}</h1>
        </div>
        @if ($shipment)<a href="{{ route('shipments.show', $shipment) }}" class="btn btn-ghost">← Назад к документам</a>@endif
    </div>

    <div class="rise rise-1 card p-4 sm:p-5 grid sm:grid-cols-3 gap-4 mb-4">
        <div>
            <label class="label" for="store">Магазин</label>
            <select id="store" name="store_id" class="field" x-model="store" @change="preview()">
                @foreach ($stores as $st)<option value="{{ $st->id }}">{{ $st->name }} — {{ $st->city }}</option>@endforeach
            </select>
        </div>
        <div>
            <label class="label" for="number">Номер УПД</label>
            <input id="number" name="number" class="field mono" value="{{ old('number', $next) }}" required>
        </div>
        <div>
            <label class="label" for="date">Дата</label>
            <input id="date" type="date" name="date" class="field" value="{{ old('date', ($shipment?->date ?? now())->format('Y-m-d')) }}" required>
        </div>
    </div>

    <div class="rise rise-2 grid lg:grid-cols-5 gap-4">
        {{-- Input --}}
        <div class="lg:col-span-2 card p-4 sm:p-5 flex flex-col gap-3">
            <div class="flex items-center justify-between gap-2">
                <label class="label mb-0" for="lines">Артикулы и количество</label>
                <label class="btn btn-ghost h-8 px-2.5 text-[12.5px] cursor-pointer">
                    <svg width="14" height="14" fill="none" stroke="currentColor" stroke-width="1.8" viewBox="0 0 24 24"><path d="M12 16V4M6 10l6-6 6 6M4 20h16"/></svg>
                    Из Excel
                    <input type="file" accept=".xlsx,.xls,.csv" class="hidden" @change="upload($event)">
                </label>
            </div>
            <textarea id="lines" x-model="text" @input.debounce.350ms="preview()" rows="14" spellcheck="false"
                      class="field mono min-h-[260px]" placeholder="870100229-42 2&#10;150100233 M 1&#10;860100209-44 x3"></textarea>
            <p class="text-[12.5px] text-muted leading-relaxed">Одна позиция на строку: <span class="mono">артикул-размер количество</span>. Можно вставить колонки прямо из Excel — разделители и «х2» тоже понимаем.</p>

            <div class="relative" @click.outside="hits = []">
                <label class="label" for="search">Найти в каталоге</label>
                <input id="search" class="field" x-model="q" @input.debounce.250ms="search()" placeholder="Название или артикул…" autocomplete="off">
                <div x-show="hits.length" x-cloak class="absolute z-20 mt-1 w-full card shadow-lg overflow-hidden">
                    <template x-for="h in hits" :key="h.id">
                        <button type="button" class="w-full text-left px-3 py-2 hover:bg-sunk flex justify-between gap-3" @click="add(h.sku)">
                            <span class="min-w-0"><span class="mono block" x-text="h.sku"></span><span class="text-[12.5px] text-muted truncate block" x-text="h.name"></span></span>
                            <span class="text-[12.5px] text-muted whitespace-nowrap" x-text="h.price > 0 ? money(h.price) + ' ₽' : 'нет цены'"></span>
                        </button>
                    </template>
                </div>
            </div>
        </div>

        {{-- Preview --}}
        <div class="lg:col-span-3 card flex flex-col min-w-0">
            <div class="flex items-center justify-between gap-3 px-4 sm:px-5 py-3 border-b border-line">
                <div class="font-medium">Проверка</div>
                <div class="flex items-center gap-1.5 text-[12.5px]">
                    <span x-show="loading" class="text-muted">проверяем…</span>
                    <span x-show="!loading && rows.length && !errCount && !warnCount" class="chip chip-ok">всё в порядке</span>
                    <span x-show="!loading && errCount" class="chip chip-err" x-text="errCount + ' с ошибками'"></span>
                    <span x-show="!loading && warnCount" class="chip chip-warn" x-text="warnCount + ' без КИЗ'"></span>
                </div>
            </div>

            <div x-show="!rows.length" class="flex-1 grid place-items-center px-6 py-16 text-center text-muted text-[14px]">
                <div>Вставьте артикулы слева —<br>здесь появится таблица будущего УПД.</div>
            </div>

            <div x-show="rows.length" x-cloak class="overflow-x-auto">
                <table class="table">
                    <thead><tr><th>Товар</th><th class="text-right">Кол-во</th><th class="text-right">Цена, ₽</th><th class="text-right">Сумма</th></tr></thead>
                    <tbody>
                    <template x-for="(r, i) in rows" :key="r.sku">
                        <tr class="rise">
                            <td class="min-w-[240px]">
                                <div class="text-[13.5px] leading-snug" x-text="r.name"></div>
                                <div class="flex flex-wrap gap-1 mt-1.5" x-show="r.issues.length || r.warnings.length || (r.suggest && r.suggest.length)">
                                    <template x-for="m in r.issues"><span class="chip chip-err" x-text="m"></span></template>
                                    <template x-for="m in r.warnings"><span class="chip chip-warn" x-text="m"></span></template>
                                    <template x-for="s in (r.suggest || [])">
                                        <button type="button" class="chip chip-mute mono hover:text-ink" @click="replace(r.sku, s)" x-text="'→ ' + s"></button>
                                    </template>
                                </div>
                                <template x-if="r.product_id">
                                    <span>
                                        <input type="hidden" :name="`items[${i}][product_id]`" :value="r.product_id">
                                        <input type="hidden" :name="`items[${i}][qty]`" :value="r.qty">
                                    </span>
                                </template>
                            </td>
                            <td class="text-right whitespace-nowrap" x-text="r.qty"></td>
                            <td class="text-right">
                                <input type="number" step="0.01" min="0" class="field h-8 w-24 text-right px-2 ml-auto" :class="price(r) <= 0 && r.product_id ? 'border-err' : ''"
                                       :name="r.product_id ? `items[${i}][price]` : null" :value="price(r)" @input="prices[r.sku] = +$event.target.value" :disabled="!r.product_id">
                            </td>
                            <td class="text-right whitespace-nowrap" x-text="money(price(r) * r.qty)"></td>
                        </tr>
                    </template>
                    </tbody>
                </table>
            </div>

            <div x-show="rows.length" x-cloak class="mt-auto flex flex-col sm:flex-row sm:items-center justify-between gap-3 px-4 sm:px-5 py-4 border-t border-line bg-paper/50 rounded-b-2xl">
                <div class="text-[14px]">
                    <span class="text-muted">Итого:</span> <span class="font-semibold" x-text="money(total) + ' ₽'"></span>
                    <span class="text-muted">·</span> <span x-text="pieces + ' шт.'"></span>
                    <span class="text-muted">·</span> <span x-text="rows.length + ' поз.'"></span>
                </div>
                <button class="btn btn-accent btn-lg" :disabled="blocked">
                    {{ $shipment ? 'Сохранить и пересобрать' : 'Создать документы' }} →
                </button>
            </div>
            <div x-show="blocked && rows.length" x-cloak class="px-5 pb-4 bg-paper/50 rounded-b-2xl text-[12.5px] text-err">Исправьте строки с «не найден» — или удалите их из списка.</div>
        </div>
    </div>
</form>
@endsection

@push('scripts')
<script>
function shipmentForm(cfg) {
    const csrf = document.querySelector('meta[name=csrf-token]').content;
    return {
        text: cfg.text, store: cfg.store, prices: { ...cfg.prices }, rows: [], loading: false, q: '', hits: [],
        init() { if (this.text.trim()) this.preview(); },
        get errCount() { return this.rows.filter(r => !r.product_id).length + this.rows.filter(r => r.product_id && r.issues.length).length; },
        get warnCount() { return this.rows.filter(r => r.warnings.length).length; },
        get blocked() { return !this.rows.length || this.rows.some(r => !r.product_id); },
        get total() { return this.rows.reduce((s, r) => s + this.price(r) * r.qty, 0); },
        get pieces() { return this.rows.reduce((s, r) => s + r.qty, 0); },
        price(r) { return this.prices[r.sku] ?? r.price ?? 0; },
        async preview() {
            if (!this.text.trim()) { this.rows = []; return; }
            this.loading = true;
            try {
                const res = await fetch(cfg.previewUrl, { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-CSRF-TOKEN': csrf, Accept: 'application/json' },
                    body: JSON.stringify({ text: this.text, store_id: this.store }) });
                this.rows = (await res.json()).lines;
            } catch (e) { toast('Не удалось проверить список', 'err'); }
            this.loading = false;
        },
        async upload(e) {
            const f = e.target.files[0]; if (!f) return;
            const fd = new FormData(); fd.append('file', f);
            const res = await fetch(cfg.parseUrl, { method: 'POST', headers: { 'X-CSRF-TOKEN': csrf, Accept: 'application/json' }, body: fd });
            if (!res.ok) return toast('Не получилось прочитать файл', 'err');
            const { text } = await res.json();
            if (!text) return toast('В файле не нашлось артикулов вида 870100229-42', 'warn');
            this.text = (this.text.trim() ? this.text.trim() + '\n' : '') + text;
            toast('Добавлено строк: ' + text.split('\n').length); e.target.value = ''; this.preview();
        },
        async search() {
            if (this.q.trim().length < 2) { this.hits = []; return; }
            this.hits = await (await fetch(cfg.searchUrl + '?q=' + encodeURIComponent(this.q))).json();
        },
        add(sku) { this.text = (this.text.trim() ? this.text.trim() + '\n' : '') + sku + ' 1'; this.q = ''; this.hits = []; this.preview(); },
        replace(from, to) {
            this.text = this.text.split('\n').map(l => {
                const n = l.trim().replace(/[;,\t]+/g, ' ').split(/\s+/);
                const sku = n[0].includes('-') ? n[0] : n[0] + '-' + (n[1] || '');
                return sku.toUpperCase() === from.toUpperCase() ? to + ' ' + (n.length > (n[0].includes('-') ? 1 : 2) ? n[n.length - 1].replace(/^[xх×]/i, '') : 1) : l;
            }).join('\n');
            this.preview();
        },
        onSubmit(e) { if (this.blocked) { e.preventDefault(); toast('Есть артикулы, которых нет в каталоге', 'err'); } },
    };
}
</script>
@endpush
