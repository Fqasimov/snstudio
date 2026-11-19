<?php

use App\Http\Controllers\CatalogController;
use App\Http\Controllers\ShipmentController;
use App\Http\Controllers\StoreController;
use Illuminate\Support\Facades\Route;

Route::get('/', [ShipmentController::class, 'dashboard'])->name('dashboard');

Route::get('/shipments', [ShipmentController::class, 'index'])->name('shipments.index');
Route::get('/shipments/new', [ShipmentController::class, 'create'])->name('shipments.create');
Route::post('/shipments/preview', [ShipmentController::class, 'preview'])->name('shipments.preview');
Route::post('/shipments/parse-file', [ShipmentController::class, 'parseFile'])->name('shipments.parseFile');
Route::post('/shipments', [ShipmentController::class, 'store'])->name('shipments.store');
Route::get('/shipments/{shipment}', [ShipmentController::class, 'show'])->name('shipments.show');
Route::get('/shipments/{shipment}/edit', [ShipmentController::class, 'edit'])->name('shipments.edit');
Route::put('/shipments/{shipment}', [ShipmentController::class, 'update'])->name('shipments.update');
Route::delete('/shipments/{shipment}', [ShipmentController::class, 'destroy'])->name('shipments.destroy');
Route::get('/shipments/{shipment}/download/{type}', [ShipmentController::class, 'download'])->name('shipments.download');

Route::get('/catalog', [CatalogController::class, 'index'])->name('catalog.index');
Route::get('/catalog/search', [CatalogController::class, 'search'])->name('catalog.search');
Route::post('/catalog/import', [CatalogController::class, 'import'])->name('catalog.import');
Route::get('/catalog/{product}/edit', [CatalogController::class, 'edit'])->name('catalog.edit');
Route::put('/catalog/{product}', [CatalogController::class, 'update'])->name('catalog.update');
Route::get('/codes', [CatalogController::class, 'codes'])->name('codes.index');
Route::post('/codes/import', [CatalogController::class, 'importCodes'])->name('codes.import');

Route::get('/stores', [StoreController::class, 'index'])->name('stores.index');
Route::post('/stores', [StoreController::class, 'store'])->name('stores.store');
Route::put('/stores/{store}', [StoreController::class, 'update'])->name('stores.update');
Route::put('/settings', [StoreController::class, 'saveSettings'])->name('settings.update');
