import Alpine from 'alpinejs';

window.Alpine = Alpine;

// Toasts: window.toast('Текст', 'ok' | 'warn' | 'err')
window.toast = (text, kind = 'ok') => window.dispatchEvent(new CustomEvent('toast', { detail: { text, kind } }));

window.money = (v) => new Intl.NumberFormat('ru-RU', { minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(v || 0);

Alpine.start();
