# HANDOFF: УПД automation for SN Studio (Laravel)

Read this first. It explains the client problem, what is already built, and exactly what is left.

## 1. Client and problem

- **Client:** clothing brand **SN Studio** (seller: ИП Юсупов Даниель Темурович, ИНН 771777715041, **без НДС**). Contact: Даша.
- They give clothes **on commission** to offline stores: **FREEDOM** (СПб, has its own spec form), **ТА** (Москва, own "шаблон загрузки ценников" form), **THE BONCH** (Москва, УПД only).
- For every shipment an employee manually types a **УПД** in **Контур.Диадок** (ЭДО), fills the **store's Excel form**, and prepares **marking codes (КИЗ, Честный ЗНАК)**. About **3 hours per УПД**.
- Goal: the user enters **item number-size + quantity + store**, and the app generates all files: 3 hours → 5–10 minutes.

### Terms
- **УПД:** invoice + delivery note. Line name format the stores use: `Юбка мини кожа крокодил, 870100229-42 (Черный, 42)`, unit `796 шт`, `Без акциза`, `без НДС`.
- **ЭДО / Диадок:** where the УПД is signed (КЭП) and sent. It can import a УПД as **XML in the ФНС 5.03 format**.
- **КИЗ:** DataMatrix code. The 31-char form `01 + GTIN14 + 21 + serial` goes into the УПД. The **GTIN is inside the code**, so codes auto-match products.
- **SKU in this app** = `артикул-размер`, e.g. `870100229-42`, `150100233-M`.

## 2. Folder contents

```
sn-studio-upd/
  HANDOFF.md            ← this file
  samples/              ← client's original files (source of truth for formats)
  upd-app/              ← Laravel 13 app (vendor/ and node_modules/ NOT copied)
```

### Sample files (`samples/`)
| File | Meaning |
|---|---|
| `Новая таблица (45).xlsx` | Finished УПД from Диадок (THE BONCH, 83 lines, qty 2 each): the target layout |
| `FREEDOM_UPD_33.xlsx` | FREEDOM spec form: header row 6, data from row 7, cols A..AA, sheet «Товарные группы» = dropdown lists |
| `ТА - 11.11.xlsx` | ТА form: header row 7, data from row 8, cols A..Z, sheet «Товарные группы» (2977 rows) |
| `Офлайн точка - ФРИДОМ Питер .numbers` | Their working file. Tabs: `Поставка` (FREEDOM-format rows), `шк` (SKU→internal barcode), `фф` (fulfillment list with full КИЗ), `для упд` / `для упд ` (УПД names + price + qty), `мартикорака` (SKU, GTIN, КИЗ31), `ЧЗ` (box, barcode, КИЗ), `джтин` (**1507 Честный ЗНАК product cards**: GTIN, name, ТН ВЭД, color, size, composition) |

Data was extracted with Python (`openpyxl`, `numbers-parser`) into **`upd-app/database/data/catalog.json`** (1379 products, 46 КИЗ codes). You don't need to re-extract.

## 3. What is built (working, tested)

**Stack:** Laravel 13, PHP 8.3, SQLite, PhpSpreadsheet 5, Tailwind v4 + Alpine.js (Vite). There's no auth yet.

### Database (`database/migrations/2026_11_19_*`)
- `products`: sku, article, size, ru_size, name, upd_name, color_ru, color_en, kind, gender, season, brand, composition, manufacturer, manufacturer_address, country, tnved, gtin, barcode, price, retail_price, **freedom_tg**, marking_type, **ta_category**, **ta_group**
- `stores`: name, city, **form** (`freedom|ta|none`), brand_label (FREEDOM wants `SNSTUDIO`, ТА wants `SN Studio`), legal_name, inn, kpp, address, contract
- `shipments` + `shipment_items` (qty, price)
- `marking_codes`: kiz (31 chars, unique), full, gtin, product_id, **shipment_item_id** (null = free)
- `settings`: seller details (overrides `config/upd.php`)
- Seeder `DatabaseSeeder` loads catalog.json and creates 3 stores.

### Services (`app/Services`), all tested in tinker
- **ShipmentParser**: parses pasted text in any form (`870100229-42 2`, `870100229 42 x2`, `150100233 M`, tab/semicolon separated, Cyrillic Х→X in sizes) or an uploaded xlsx. `resolve()` merges duplicates, attaches products, returns per-line `issues` (not found / no price / no GTIN / no ТН ВЭД / no store category) and `warnings` (not enough КИЗ), with suggestions of existing sizes.
- **CodeAllocator**: reserves free КИЗ per item (by product), `release()` frees them on delete/edit.
- **DocumentBuilder**: `updXlsx()` (Диадок print layout), `updXml()` (ФНС 5.03 `ON_NSCHFDOPPR`, windows-1251, КИЗ in `ДопСведТов/НомСредИдентТов/КИЗ`), `storeForm()` (fills the **original** FREEDOM/ТА templates in `storage/app/templates/`, keeps dropdown sheets), `markingXlsx()`, `zip()`. Generation takes about 0.1–0.4 s.
- **Importer**: `products()` imports any FREEDOM/ТА-style xlsx by header names (upsert by SKU); `codes()` / `codesFromFile()` finds every DataMatrix code in any text/xlsx by regex and matches it to products via the embedded GTIN.
- **Note:** `storage/app/templates/ta.xlsx` was trimmed (the original had formatting on 1M empty rows, which is too big for PhpSpreadsheet). Only the «Спецификация» sheet was trimmed to 400 rows; «Товарные группы» is intact.

### HTTP layer: done
- `routes/web.php`: 25 routes (dashboard, shipments CRUD + `preview` JSON + `parse-file` + `download/{upd|xml|marking|form|zip}`, catalog list/search/edit/import, codes list/import, stores CRUD, seller settings).
- Controllers: `ShipmentController`, `CatalogController`, `StoreController` (complete).

### Front-end: started
- `resources/css/app.css`: design tokens and components are done (`.btn`, `.btn-primary/accent/ghost`, `.card`, `.field`, `.label`, `.chip-*`, `.table`, `.navlink`, `.rise` animation). Palette: warm paper neutrals + brand burgundy accent `#7a2e2e`. Fonts: **Onest** (Cyrillic) + **JetBrains Mono** for SKUs/codes. Motion: `cubic-bezier(.23,1,.32,1)`, 160 ms, `scale(.97)` on press, honors reduced motion. These are Emil Kowalski–style principles, applied by hand; the "impeccable"/"emil" skills are not installed locally.
- `resources/js/app.js`: Alpine, `window.toast(text, kind)`, `window.money()`.
- `npm install` was done locally (alpinejs added to package.json).

## 4. What is LEFT to do

### A. Blade views (none exist yet; controllers reference these)
1. `layouts/app.blade.php`: sidebar nav (Обзор, Новая отгрузка, Отгрузки, Каталог, Коды маркировки, Магазины), Google/Bunny fonts Onest + JetBrains Mono, `@vite`, toast stack (listens to `toast` window event + `session('toast')`), mobile top bar.
2. `dashboard.blade.php`: vars `$stats` (products, freeCodes, shipments, month), `$recent`, `$stores`. Big "Новая отгрузка" CTA, explanation of the 3 steps.
3. `shipments/form.blade.php` (**the core screen**). Vars: `$stores`, `$shipment` (null on create), `$next` (number), `$lines` (prefill text), `$prices` (edit only). Store select, number, date; big textarea "вставьте артикулы"; xlsx upload → POST `shipments.parseFile` → fills textarea; autocomplete via GET `catalog.search?q=`. Debounced POST `shipments.preview` {text, store_id} → table: name, qty, editable price, sum, issue/warning chips, suggestions. Total + pieces. Submit `items[n][product_id|qty|price]` to `shipments.store` / `shipments.update` (PUT). Block submit while any line has a "не найден" issue.
4. `shipments/index.blade.php`: `$shipments` paginated.
5. `shipments/show.blade.php`: vars `$s`, `$missing` (sku→missing КИЗ count). Download cards: ZIP (primary), УПД xlsx, УПД XML, store form (if store form ≠ none), marking list. Items table with assigned КИЗ count. Edit/delete buttons. A short "how to load into Диадок" instruction.
6. `catalog/index.blade.php`: `$products` (with `free_codes`), `$counts`, search `q`, filters `filter=noprice|incomplete|codes`; import form → `catalog.import`.
7. `catalog/edit.blade.php`: `$p`, PUT `catalog.update` with all fields, `back` hidden input.
8. `catalog/codes.blade.php`: `$free`, `$used`, `$unmatched`, `$latest`; paste textarea or file → `codes.import`.
9. `stores/index.blade.php`: `$stores`, `$seller`; edit each store inline (PUT `stores.update`), add store (POST `stores.store`), seller form (PUT `settings.update`).

### B. Then
- `npm run build`, `php artisan migrate:fresh --seed` (clears test shipments T1/T2), run `php artisan serve`, test the full flow in a browser: create a FREEDOM shipment by pasting lines from `samples` → download all 4 files → open them and compare with the sample files.
- Write `README_RU.md` for the client (how to use, in Russian).
- Build a **shareable demo artifact** (static HTML, client-side, with a slice of the sample catalog) that shows the flow to the client: paste lines → live table → "download" previews.

### C. Known gaps / questions for the client
1. **XML must be test-imported in Диадок.** It's built to the 5.03 spec from memory and not validated against the XSD. Ask Даша for a real exported УПД XML to compare.
2. Qty 2–3 per item: the app uses one УПД line with qty N + N КИЗ. Confirm with the client.
3. ТА store requisites (ИНН, legal name) are empty in the seeder. FREEDOM's ИНН is unknown.
4. 1269 products have no price yet (prices only existed for shipped items). They're editable in the catalog or via import.
5. `freedom_tg` / `ta_group` for products never sent to those stores were inferred from product kind; check them.
6. Later: Диадок API integration (auto-send), auth/users.

## 5. Run locally

```bash
cd upd-app
composer install
npm install && npm run build
cp .env.example .env   # only if .env is missing; then: php artisan key:generate
touch database/database.sqlite
php artisan migrate:fresh --seed
php artisan serve
```
