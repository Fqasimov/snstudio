<?php

namespace App\Services;

use App\Models\Shipment;
use App\Models\Setting;
use Illuminate\Support\Str;
use PhpOffice\PhpSpreadsheet\IOFactory;
use PhpOffice\PhpSpreadsheet\Spreadsheet;
use PhpOffice\PhpSpreadsheet\Style\Alignment;
use PhpOffice\PhpSpreadsheet\Style\Border;
use PhpOffice\PhpSpreadsheet\Writer\Xlsx;
use ZipArchive;

/**
 * Builds every file a shipment needs:
 *  - УПД (.xlsx, same layout as the Диадок printout the client sent)
 *  - УПД (.xml, ФНС format 5.03 for import into Диадок, with КИЗ per line)
 *  - the store's own spec form (FREEDOM / ТА) filled into their original template
 *  - marking list (one row per КИЗ)
 */
class DocumentBuilder
{
    private string $dir;

    public function __construct(private Shipment $s)
    {
        $s->loadMissing('store', 'items.product', 'items.codes');
        $this->dir = storage_path("app/shipments/{$s->id}");
        @mkdir($this->dir, 0775, true);
    }

    public static function money(float $v): string
    {
        return number_format($v, 2, ',', ' ');
    }

    private function base(): string
    {
        return 'Отгрузка_'.$this->s->number.'_'.Str::slug($this->s->store->name, '_');
    }

    /** @return array<string, string> label => absolute path */
    public function all(): array
    {
        $files = [
            'УПД (Excel)' => $this->updXlsx(),
            'УПД для Диадока (XML)' => $this->updXml(),
            'Маркировка (КИЗ)' => $this->markingXlsx(),
        ];
        if ($form = $this->storeForm()) {
            $files['Форма магазина '.$this->s->store->name] = $form;
        }

        return $files;
    }

    public function zip(): string
    {
        $path = "{$this->dir}/{$this->base()}.zip";
        @unlink($path);
        $zip = new ZipArchive;
        $zip->open($path, ZipArchive::CREATE);
        foreach ($this->all() as $file) $zip->addFile($file, basename($file));
        $zip->close();

        return $path;
    }

    // ---------------------------------------------------------------- УПД .xlsx

    public function updXlsx(): string
    {
        $s = $this->s;
        $seller = Setting::seller();
        $st = $s->store;
        $date = $s->date->format('d.m.Y');

        $book = new Spreadsheet;
        $ws = $book->getActiveSheet()->setTitle('УПД');
        $ws->getDefaultRowDimension()->setRowHeight(-1);
        foreach (['A' => 8, 'B' => 6, 'C' => 52, 'D' => 7, 'E' => 7, 'F' => 7, 'G' => 9, 'H' => 13, 'I' => 15, 'J' => 11, 'K' => 10, 'L' => 11, 'M' => 15, 'N' => 8, 'O' => 10, 'P' => 14] as $c => $w) {
            $ws->getColumnDimension($c)->setWidth($w);
        }

        $ws->setCellValue('A1', "УПД\nСтатус: 1");
        $ws->setCellValue('B1', implode("\n", [
            "Счет-фактура № {$s->number} от {$date}",
            '(1а) Продавец: '.$seller['name'],
            '(2) Адрес: '.$seller['address'],
            '(2а) ИНН/КПП продавца: '.$seller['inn'],
            '(3) Грузоотправитель: он же. Грузополучатель: '.trim($st->legal_name.', '.$st->address, ', '),
            "(5) Документ об отгрузке: УПД № {$s->number} от {$date}",
            '(6) Покупатель: '.($st->legal_name ?: $st->name),
            '(6а) Адрес: '.($st->address ?: '—'),
            '(6б) ИНН/КПП покупателя: '.trim($st->inn.($st->kpp ? '/'.$st->kpp : '')) ?: '—',
            '(7) Валюта: Российский рубль, 643',
        ]));
        $ws->mergeCells('B1:P1');
        $ws->getRowDimension(1)->setRowHeight(150);

        $heads = ['A' => 'Код товара', 'B' => '№ п/п', 'C' => 'Наименование товара', 'D' => 'Код вида товара', 'E' => 'Ед. изм. код', 'F' => 'Ед. изм.', 'G' => 'Количество', 'H' => 'Цена за единицу', 'I' => 'Стоимость без налога', 'J' => 'В т.ч. акциз', 'K' => 'Налоговая ставка', 'L' => 'Сумма налога', 'M' => 'Стоимость с налогом', 'N' => 'Страна, код', 'O' => 'Страна', 'P' => 'Рег. номер ДТ'];
        $nums = ['A' => 'А', 'B' => '1', 'C' => '1а', 'D' => '1б', 'E' => '2', 'F' => '2а', 'G' => '3', 'H' => '4', 'I' => '5', 'J' => '6', 'K' => '7', 'L' => '8', 'M' => '9', 'N' => '10', 'O' => '10а', 'P' => '11'];
        foreach ($heads as $c => $h) {
            $ws->setCellValue("{$c}2", $h);
            $ws->setCellValue("{$c}3", $nums[$c]);
        }

        $r = 4;
        $total = 0;
        foreach ($s->items as $i => $item) {
            $sum = $item->qty * $item->price;
            $total += $sum;
            $ws->fromArray([$item->product->sku, $i + 1, $item->product->updLineName(), '', '796', 'шт', $item->qty, $item->price, $sum, 'Без акциза', 'без НДС', 'без НДС', $sum, '', '', ''], null, "A{$r}");
            $r++;
        }
        $ws->setCellValue("B{$r}", 'Всего к оплате (9)');
        $ws->mergeCells("B{$r}:H{$r}");
        $ws->setCellValue("I{$r}", $total);
        $ws->setCellValue("J{$r}", '×');
        $ws->setCellValue("K{$r}", '×');
        $ws->setCellValue("L{$r}", 'без НДС');
        $ws->setCellValue("M{$r}", $total);
        $last = $r;

        $ws->setCellValue('A'.($r + 2), 'Индивидуальный предприниматель или иное уполномоченное лицо: '.$seller['signer']);
        $ws->setCellValue('A'.($r + 3), 'Основание передачи (сдачи) / получения (приемки): '.($st->contract ?: '—'));

        $ws->getStyle("A1:P{$last}")->getAlignment()->setWrapText(true)->setVertical(Alignment::VERTICAL_TOP);
        $ws->getStyle("A2:P3")->getFont()->setBold(true)->setSize(9);
        $ws->getStyle("A2:P3")->getAlignment()->setHorizontal(Alignment::HORIZONTAL_CENTER);
        $ws->getStyle("A2:P{$last}")->getBorders()->getAllBorders()->setBorderStyle(Border::BORDER_THIN);
        $ws->getStyle("H4:I{$last}")->getNumberFormat()->setFormatCode('# ##0.00');
        $ws->getStyle("M4:M{$last}")->getNumberFormat()->setFormatCode('# ##0.00');
        $ws->getStyle("B{$last}:M{$last}")->getFont()->setBold(true);
        $ws->freezePane('A4');

        $path = "{$this->dir}/УПД_{$s->number}.xlsx";
        (new Xlsx($book))->save($path);

        return $path;
    }

    // ---------------------------------------------------------------- УПД .xml (ФНС 5.03)

    public function updXml(): string
    {
        $s = $this->s;
        $seller = Setting::seller();
        $st = $s->store;
        $d = $s->date->format('d.m.Y');
        $guid = (string) Str::uuid();
        $fileId = 'ON_NSCHFDOPPR__'.$seller['inn'].'_'.$s->date->format('Ymd').'_'.$guid;

        $x = new \XMLWriter;
        $x->openMemory();
        $x->setIndent(true);
        $x->startDocument('1.0', 'windows-1251');
        $x->startElement('Файл');
        $x->writeAttribute('ИдФайл', $fileId);
        $x->writeAttribute('ВерсФорм', '5.03');
        $x->writeAttribute('ВерсПрог', 'SN Studio Отгрузки 1.0');

        $x->startElement('Документ');
        foreach (['КНД' => '1115131', 'Функция' => 'СЧФДОП', 'ПоФактХЖ' => 'Документ об отгрузке товаров (выполнении работ), передаче имущественных прав (документ об оказании услуг)', 'НаимДокОпр' => 'Счет-фактура и документ об отгрузке товаров (выполнении работ), передаче имущественных прав (документ об оказании услуг)', 'ДатаИнфПр' => now()->format('d.m.Y'), 'ВремИнфПр' => now()->format('H.i.s'), 'НаимЭконСубСост' => $seller['name']] as $k => $v) {
            $x->writeAttribute($k, $v);
        }

        $x->startElement('СвСчФакт');
        $x->writeAttribute('НомерДок', $s->number);
        $x->writeAttribute('ДатаДок', $d);
        $this->party($x, 'СвПрод', $seller['name'], $seller['inn'], '', $seller['address']);
        $x->startElement('ГрузОт');
        $x->writeElement('ОнЖе', 'он же');
        $x->endElement();
        $this->party($x, 'ГрузПолуч', $st->legal_name ?: $st->name, $st->inn, $st->kpp, $st->address);
        $this->party($x, 'СвПокуп', $st->legal_name ?: $st->name, $st->inn, $st->kpp, $st->address);
        $x->startElement('ДенИзм');
        $x->writeAttribute('КодОКВ', '643');
        $x->writeAttribute('НаимОКВ', 'Российский рубль');
        $x->endElement();
        $x->endElement(); // СвСчФакт

        $x->startElement('ТаблСчФакт');
        $total = 0;
        foreach ($s->items as $i => $item) {
            $sum = $item->qty * $item->price;
            $total += $sum;
            $x->startElement('СведТов');
            foreach (['НомСтр' => $i + 1, 'НаимТов' => $item->product->updLineName(), 'ОКЕИ_Тов' => '796', 'НаимЕдИзм' => 'шт', 'КолТов' => $item->qty, 'ЦенаТов' => number_format($item->price, 2, '.', ''), 'СтТовБезНДС' => number_format($sum, 2, '.', ''), 'НалСт' => 'без НДС', 'СтТовУчНал' => number_format($sum, 2, '.', '')] as $k => $v) {
                $x->writeAttribute($k, (string) $v);
            }
            $x->startElement('Акциз');
            $x->writeElement('БезАкциз', 'без акциза');
            $x->endElement();
            $x->startElement('СумНал');
            $x->writeElement('БезНДС', 'без НДС');
            $x->endElement();
            $x->startElement('ДопСведТов');
            $x->writeAttribute('ПрТовРаб', '1');
            $x->writeAttribute('КодТов', $item->product->sku);
            $x->writeAttribute('НаимЕдИзм', 'шт');
            if ($item->codes->isNotEmpty()) {
                $x->startElement('НомСредИдентТов');
                foreach ($item->codes as $c) $x->writeElement('КИЗ', $c->kiz);
                $x->endElement();
            }
            $x->endElement(); // ДопСведТов
            $x->endElement(); // СведТов
        }
        $x->startElement('ВсегоОпл');
        $x->writeAttribute('СтТовБезНДСВсего', number_format($total, 2, '.', ''));
        $x->writeAttribute('СтТовУчНалВсего', number_format($total, 2, '.', ''));
        $x->startElement('СумНалВсего');
        $x->writeElement('БезНДС', 'без НДС');
        $x->endElement();
        $x->endElement();
        $x->endElement(); // ТаблСчФакт

        $x->startElement('СвПродПер');
        $x->startElement('СвПер');
        $x->writeAttribute('СодОпер', 'Товары переданы');
        $x->writeAttribute('ДатаПер', $d);
        $x->startElement('ОснПер');
        $x->writeAttribute('РеквНаимДок', $st->contract ?: 'Без документа-основания');
        $x->writeAttribute('РеквНомерДок', '-');
        $x->writeAttribute('РеквДатаДок', $d);
        $x->endElement();
        $x->endElement();
        $x->endElement();

        $x->startElement('Подписант');
        $x->writeAttribute('ОблПолн', '6');
        $x->writeAttribute('Статус', '1');
        $x->writeAttribute('ОснПолн', 'Должностные обязанности');
        $x->startElement('ИП');
        $x->writeAttribute('ИННФЛ', $seller['inn']);
        $this->fio($x, $seller['signer']);
        $x->endElement();
        $x->endElement();

        $x->endElement(); // Документ
        $x->endElement(); // Файл
        $xml = $x->outputMemory();
        // XMLWriter already encodes the output as windows-1251 (declared in startDocument)

        array_map('unlink', glob("{$this->dir}/*.xml") ?: []);
        $path = "{$this->dir}/{$fileId}.xml";
        file_put_contents($path, $xml);

        return $path;
    }

    private function party(\XMLWriter $x, string $tag, string $name, string $inn, string $kpp, ?string $address): void
    {
        $x->startElement($tag);
        $x->startElement('ИдСв');
        $isCompany = strlen($inn) === 10 || preg_match('/^(ООО|АО|ПАО|ЗАО|ОАО|НАО)\b/u', $name);
        if (! $isCompany) {
            $x->startElement('СвИП');
            if ($inn) $x->writeAttribute('ИННФЛ', $inn);
            $this->fio($x, preg_replace('/^ИП\s+/u', '', $name));
            $x->endElement();
        } else {
            $x->startElement('СвЮЛУч');
            $x->writeAttribute('НаимОрг', $name);
            if ($inn) $x->writeAttribute('ИННЮЛ', $inn);
            if ($kpp) $x->writeAttribute('КПП', $kpp);
            $x->endElement();
        }
        $x->endElement();
        if ($address) {
            $x->startElement('Адрес');
            $x->startElement('АдрИнф');
            $x->writeAttribute('КодСтр', '643');
            $x->writeAttribute('АдрТекст', $address);
            $x->endElement();
            $x->endElement();
        }
        $x->endElement();
    }

    private function fio(\XMLWriter $x, string $full): void
    {
        $p = preg_split('/\s+/u', trim($full));
        $x->startElement('ФИО');
        $x->writeAttribute('Фамилия', $p[0] ?? '');
        $x->writeAttribute('Имя', $p[1] ?? '');
        if (! empty($p[2])) $x->writeAttribute('Отчество', $p[2]);
        $x->endElement();
    }

    // ---------------------------------------------------------------- store forms

    public function storeForm(): ?string
    {
        return match ($this->s->store->form) {
            'freedom' => $this->freedom(),
            'ta' => $this->ta(),
            default => null,
        };
    }

    /** FREEDOM: header on row 6, data from row 7, columns A..AA; keeps their «Товарные группы» sheet. */
    private function freedom(): string
    {
        $book = IOFactory::load(storage_path('app/templates/freedom.xlsx'));
        $ws = $book->getSheetByName('Спецификация');
        $this->clearRows($ws, 7, 'AA');
        $st = $this->s->store;
        $ws->setCellValue('A2', 'Принципал: '.Setting::seller()['name']);
        $ws->setCellValue('A3', 'Договор реализации (номер, дата) : '.$st->contract);

        $r = 7;
        foreach ($this->s->items as $item) {
            $p = $item->product;
            $ws->fromArray([
                $p->article, $p->name, $p->freedom_tg, '', '', $p->gender, '', $st->brand_label ?: $p->brand, $p->composition,
                '', '', '', '', '', '', $p->manufacturer, $p->manufacturer_address, $p->country, $p->tnved,
                $p->color_en, $p->size, $p->ru_size, $p->gtin, $p->marking_type, '', $item->price, $item->qty,
            ], null, "A{$r}");
            $ws->getCell("S{$r}")->setValueExplicit($p->tnved, \PhpOffice\PhpSpreadsheet\Cell\DataType::TYPE_STRING);
            $ws->getCell("W{$r}")->setValueExplicit($p->gtin, \PhpOffice\PhpSpreadsheet\Cell\DataType::TYPE_STRING);
            $r++;
        }
        $path = "{$this->dir}/FREEDOM_{$this->s->number}.xlsx";
        (new Xlsx($book))->save($path);

        return $path;
    }

    /** ТА («Шаблон загрузки ценников»): header on row 7, data from row 8, columns A..Z. */
    private function ta(): string
    {
        $book = IOFactory::load(storage_path('app/templates/ta.xlsx'));
        $ws = $book->getSheetByName('Спецификация');
        $this->clearRows($ws, 8, 'Z');
        $ws->setCellValue('A2', 'Комитент: '.Setting::seller()['name']);
        $st = $this->s->store;

        $r = 8;
        foreach ($this->s->items as $item) {
            $p = $item->product;
            $ws->fromArray([
                $p->sku, $p->name, $p->ta_category, $p->ta_group, $p->gender, $p->season, $st->brand_label ?: $p->brand, $p->composition,
                '', '', '', '', '', '', $p->manufacturer, $p->manufacturer_address, $p->country, $p->tnved, '',
                $p->color_ru, $p->size, $p->ru_size, $p->barcode ?: $p->gtin, $item->price, $p->retail_price ?: $item->price, $item->qty,
            ], null, "A{$r}");
            foreach (['R' => $p->tnved, 'W' => $p->barcode ?: $p->gtin] as $c => $v) {
                $ws->getCell("{$c}{$r}")->setValueExplicit($v, \PhpOffice\PhpSpreadsheet\Cell\DataType::TYPE_STRING);
            }
            $r++;
        }
        $path = "{$this->dir}/TA_{$this->s->number}.xlsx";
        (new Xlsx($book))->save($path);

        return $path;
    }

    private function clearRows($ws, int $from, string $lastCol): void
    {
        $max = min($ws->getHighestDataRow(), 5000);
        if ($max >= $from) {
            $ws->rangeToArray("A{$from}:{$lastCol}{$max}"); // touch
            foreach ($ws->getRowIterator($from, $max) as $row) {
                foreach ($row->getCellIterator('A', $lastCol) as $cell) $cell->setValue(null);
            }
        }
    }

    // ---------------------------------------------------------------- marking list

    public function markingXlsx(): string
    {
        $book = new Spreadsheet;
        $ws = $book->getActiveSheet()->setTitle('КИЗ');
        $ws->fromArray(['№ строки УПД', 'Наименование', 'Артикул', 'GTIN', 'КИЗ (31 знак)', 'Полный код'], null, 'A1');
        $r = 2;
        foreach ($this->s->items as $i => $item) {
            foreach ($item->codes as $c) {
                $ws->fromArray([$i + 1, $item->product->updLineName(), $item->product->sku, $item->product->gtin, $c->kiz, $c->full], null, "A{$r}");
                foreach (['D' => $item->product->gtin, 'E' => $c->kiz, 'F' => (string) $c->full] as $col => $v) {
                    $ws->getCell("{$col}{$r}")->setValueExplicit($v, \PhpOffice\PhpSpreadsheet\Cell\DataType::TYPE_STRING);
                }
                $r++;
            }
        }
        $ws->getStyle('A1:F1')->getFont()->setBold(true);
        foreach (['A' => 8, 'B' => 50, 'C' => 16, 'D' => 16, 'E' => 36, 'F' => 60] as $c => $w) $ws->getColumnDimension($c)->setWidth($w);
        $ws->freezePane('A2');

        $path = "{$this->dir}/Маркировка_{$this->s->number}.xlsx";
        (new Xlsx($book))->save($path);

        return $path;
    }
}
