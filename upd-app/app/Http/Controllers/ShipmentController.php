<?php

namespace App\Http\Controllers;

use App\Models\MarkingCode;
use App\Models\Product;
use App\Models\Shipment;
use App\Models\Store;
use App\Services\CodeAllocator;
use App\Services\DocumentBuilder;
use App\Services\ShipmentParser;
use Illuminate\Http\Request;
use Illuminate\Support\Facades\DB;

class ShipmentController extends Controller
{
    public function dashboard()
    {
        return view('dashboard', [
            'recent' => Shipment::with('store', 'items')->latest()->take(6)->get(),
            'stats' => [
                'products' => Product::count(),
                'freeCodes' => MarkingCode::whereNull('shipment_item_id')->count(),
                'shipments' => Shipment::count(),
                'month' => Shipment::where('date', '>=', now()->startOfMonth())->with('items')->get()->sum(fn ($s) => $s->total()),
            ],
            'stores' => Store::withCount('shipments')->get(),
        ]);
    }

    public function index()
    {
        return view('shipments.index', ['shipments' => Shipment::with('store', 'items')->latest()->paginate(30)]);
    }

    public function create()
    {
        $next = (int) Shipment::max(DB::raw('CAST(number AS INTEGER)')) + 1;

        return view('shipments.form', ['stores' => Store::all(), 'shipment' => null, 'next' => $next, 'lines' => []]);
    }

    public function edit(Shipment $shipment)
    {
        $lines = $shipment->items()->with('product')->get()->map(fn ($i) => "{$i->product->sku} {$i->qty}")->implode("\n");

        return view('shipments.form', ['stores' => Store::all(), 'shipment' => $shipment, 'next' => $shipment->number, 'lines' => $lines,
            'prices' => $shipment->items->mapWithKeys(fn ($i) => [$i->product->sku => $i->price])]);
    }

    /** Live validation while the user types / pastes. */
    public function preview(Request $r, ShipmentParser $parser)
    {
        $store = Store::find($r->integer('store_id'));
        $lines = $parser->parseText((string) $r->input('text'));

        return response()->json(['lines' => $parser->resolve($lines, $store)]);
    }

    public function parseFile(Request $r, ShipmentParser $parser)
    {
        $r->validate(['file' => 'required|file|max:10240']);
        $lines = $parser->parseFile($r->file('file')->getRealPath());

        return response()->json(['text' => collect($lines)->map(fn ($l) => "{$l['sku']} {$l['qty']}")->implode("\n")]);
    }

    public function store(Request $r)
    {
        $data = $this->validated($r);
        $shipment = DB::transaction(function () use ($data) {
            $s = Shipment::create(['store_id' => $data['store_id'], 'number' => $data['number'], 'date' => $data['date'], 'status' => 'ready']);
            $this->syncItems($s, $data['items']);

            return $s;
        });

        return redirect()->route('shipments.show', $shipment)->with('toast', 'Отгрузка создана, документы готовы');
    }

    public function update(Request $r, Shipment $shipment)
    {
        $data = $this->validated($r);
        DB::transaction(function () use ($shipment, $data) {
            (new CodeAllocator)->release($shipment);
            $shipment->update(['store_id' => $data['store_id'], 'number' => $data['number'], 'date' => $data['date']]);
            $shipment->items()->delete();
            $this->syncItems($shipment, $data['items']);
        });

        return redirect()->route('shipments.show', $shipment)->with('toast', 'Отгрузка обновлена');
    }

    private function validated(Request $r): array
    {
        return $r->validate([
            'store_id' => 'required|exists:stores,id',
            'number' => 'required|string|max:40',
            'date' => 'required|date',
            'items' => 'required|array|min:1',
            'items.*.product_id' => 'required|exists:products,id',
            'items.*.qty' => 'required|integer|min:1',
            'items.*.price' => 'required|numeric|min:0',
        ], ['items.required' => 'Добавьте хотя бы одну позицию из каталога']);
    }

    private function syncItems(Shipment $s, array $items): void
    {
        foreach ($items as $i) {
            $s->items()->create(['product_id' => $i['product_id'], 'qty' => $i['qty'], 'price' => $i['price']]);
        }
        $missing = (new CodeAllocator)->allocate($s);
        session()->flash('missing', $missing);
    }

    public function show(Shipment $shipment)
    {
        $shipment->load('store', 'items.product', 'items.codes');
        $missing = $shipment->items->filter(fn ($i) => $i->codes->count() < $i->qty)
            ->mapWithKeys(fn ($i) => [$i->product->sku => $i->qty - $i->codes->count()]);

        return view('shipments.show', ['s' => $shipment, 'missing' => $missing]);
    }

    public function download(Shipment $shipment, string $type)
    {
        $shipment->load('items.codes');
        (new CodeAllocator)->allocate($shipment); // pick up codes imported after creation
        $b = new DocumentBuilder($shipment->fresh());
        $path = match ($type) {
            'upd' => $b->updXlsx(), 'xml' => $b->updXml(), 'marking' => $b->markingXlsx(),
            'form' => $b->storeForm() ?? abort(404), 'zip' => $b->zip(), default => abort(404),
        };

        return response()->download($path, basename($path));
    }

    public function destroy(Shipment $shipment)
    {
        (new CodeAllocator)->release($shipment);
        $shipment->delete();

        return redirect()->route('shipments.index')->with('toast', 'Отгрузка удалена, коды маркировки освобождены');
    }
}
