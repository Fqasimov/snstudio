<!doctype html>
<html lang="ru">
<head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <meta name="csrf-token" content="{{ csrf_token() }}">
    <title>@yield('title', 'УПД') · SN Studio</title>
    <link rel="preconnect" href="https://fonts.bunny.net">
    <link href="https://fonts.bunny.net/css?family=onest:400,500,600,700|jetbrains-mono:400,500&display=swap" rel="stylesheet">
    @vite(['resources/css/app.css', 'resources/js/app.js'])
</head>
<body class="min-h-screen">
@php
    $nav = [
        ['dashboard', 'Обзор', 'M3 12l9-8 9 8M5 10v10h14V10'],
        ['shipments.create', 'Новая отгрузка', 'M12 5v14M5 12h14'],
        ['shipments.index', 'Отгрузки', 'M4 6h16M4 12h16M4 18h10'],
        ['catalog.index', 'Каталог', 'M4 4h7v7H4zM13 4h7v7h-7zM4 13h7v7H4zM13 13h7v7h-7z'],
        ['codes.index', 'Коды маркировки', 'M4 4h4v4H4zM16 4h4v4h-4zM4 16h4v4H4zM12 12h2v2h-2zM16 16h4v4h-4zM12 4v4M4 12h4'],
        ['stores.index', 'Магазины', 'M4 9l2-5h12l2 5M4 9v11h16V9M4 9h16M9 20v-6h6v6'],
    ];
    $active = fn ($r) => request()->routeIs($r) || ($r === 'shipments.index' && request()->routeIs('shipments.show', 'shipments.edit')) || ($r === 'catalog.index' && request()->routeIs('catalog.edit'));
@endphp
<div x-data="{ menu: false }" class="lg:flex">
    {{-- Mobile top bar --}}
    <header class="lg:hidden sticky top-0 z-30 flex items-center justify-between h-14 px-4 bg-paper/90 backdrop-blur border-b border-line">
        <a href="{{ route('dashboard') }}" class="font-semibold tracking-tight">SN Studio <span class="text-muted font-normal">· УПД</span></a>
        <button class="btn btn-ghost" @click="menu = !menu" aria-label="Меню">
            <svg width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.8" viewBox="0 0 24 24"><path d="M4 7h16M4 12h16M4 17h16"/></svg>
        </button>
    </header>

    <aside :class="menu ? 'block' : 'hidden'" class="lg:block lg:sticky lg:top-0 lg:h-screen lg:w-60 shrink-0 border-r border-line px-3 py-5 bg-paper">
        <a href="{{ route('dashboard') }}" class="hidden lg:block px-3 mb-6">
            <div class="font-semibold tracking-tight text-[17px]">SN Studio</div>
            <div class="text-[12.5px] text-muted">Документы для отгрузок</div>
        </a>
        <nav class="space-y-0.5">
            @foreach ($nav as [$route, $label, $icon])
                <a href="{{ route($route) }}" class="navlink" @if($active($route)) aria-current="page" @endif>
                    <svg width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" viewBox="0 0 24 24"><path d="{{ $icon }}"/></svg>
                    {{ $label }}
                </a>
            @endforeach
        </nav>
    </aside>

    <main class="flex-1 min-w-0 px-4 sm:px-8 py-6 sm:py-10 max-w-6xl">
        @if ($errors->any())
            <div class="card border-err/30 bg-err-soft text-err px-4 py-3 mb-6 text-[14px]">
                @foreach ($errors->all() as $e) <div>{{ $e }}</div> @endforeach
            </div>
        @endif
        @yield('content')
    </main>
</div>

{{-- Toasts --}}
<div x-data="{ items: [], push(t, k) { const id = Date.now() + Math.random(); this.items.push({ id, t, k }); setTimeout(() => this.items = this.items.filter(i => i.id !== id), 4200) } }"
     x-init="@if(session('toast')) push(@js(session('toast')), 'ok') @endif"
     @toast.window="push($event.detail.text, $event.detail.kind)"
     class="fixed bottom-4 right-4 left-4 sm:left-auto z-50 flex flex-col gap-2 items-end pointer-events-none">
    <template x-for="i in items" :key="i.id">
        <div class="rise pointer-events-auto card shadow-lg px-4 py-3 text-[14px] max-w-sm flex items-start gap-2.5">
            <span class="mt-1.5 size-2 rounded-full shrink-0" :class="{ 'bg-ok': i.k === 'ok', 'bg-warn': i.k === 'warn', 'bg-err': i.k === 'err' }"></span>
            <span x-text="i.t"></span>
        </div>
    </template>
</div>
@stack('scripts')
</body>
</html>
