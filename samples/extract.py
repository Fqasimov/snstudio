import sys, json, openpyxl
from numbers_parser import Document
num, freedom, ta, out = sys.argv[1:5]
d = Document(num)
def tab(name):
    for s in d.sheets:
        if s.name == name or s.name.strip() == name: return s.tables[0].rows(values_only=True)
def s(v):
    if v is None: return ''
    if isinstance(v, float) and v.is_integer(): v = int(v)
    return str(v).strip()
res = {}
rows = tab('Поставка'); hdr = rows[0]
res['supply'] = [[s(x) for x in r] for r in rows[1:] if s(r[0])]
rows = tab('джтин'); res['gtin_hdr'] = [s(x) for x in rows[0]]
res['gtin']=[]
res['ff'] = [[s(x) for x in r[:8]] for r in tab('фф')[2:] if s(r[2])]
res['mark'] = [[s(x) for x in r[:3]] for r in tab('мартикорака') if s(r[0])]
res['chz'] = [[s(x) for x in r[:4]] for r in tab('ЧЗ')[1:] if s(r[1])]
res['shk'] = [[s(x) for x in r[:2]] for r in tab('шк')[1:] if s(r[0])]
res['upd_names'] = [[s(x) for x in r[:4]] for r in tab('для упд ')[1:] if s(r[0])]
ws = openpyxl.load_workbook(ta, data_only=True)['Спецификация']
res['ta'] = [[s(c) for c in r] for r in ws.iter_rows(min_row=8, max_row=600, max_col=26, values_only=True) if r[0]]
ws = openpyxl.load_workbook(freedom, data_only=True)['Спецификация']
res['freedom'] = [[s(c) for c in r] for r in ws.iter_rows(min_row=7, max_row=600, max_col=27, values_only=True) if r[0]]
for k,v in res.items(): print(k, len(v), v[0] if v else '')
json.dump(res, open(out,'w'), ensure_ascii=False)

# ---- GTIN cards (header row may be offset)
rows = tab('джтин'); hi = next(i for i,r in enumerate(rows) if 'GTIN' in [s(x) for x in r]); H=[s(x) for x in rows[hi]]
def col(name, n=0):
    idx=[i for i,h in enumerate(H) if h.startswith(name)]; return idx[n] if len(idx)>n else None
gt = []
for r in rows[hi+1:]:
    if not s(r[col('GTIN')]): continue
    g = lambda nm,n=0: s(r[col(nm,n)]) if col(nm,n) is not None else ''
    gt.append(dict(gtin=g('GTIN'), name=g('Наименование товара'), brand=g('Бренд'), kind=g('Вид товара'),
        tnved=g('Код ТН ВЭД'), country=g('Страна производства'), color=g('Цвет'), size=g('Размер'),
        composition=g('Состав'), gender=g('Целевой пол'), article=g('Артикул').replace('Артикул','').strip()))
print('gtin cards', len(gt), gt[0])
res['gtin'] = gt
json.dump(res, open(out,'w'), ensure_ascii=False)
