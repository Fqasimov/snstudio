import sys, json, re, collections
src = json.load(open(sys.argv[1])); out = sys.argv[2]
def nz(sz): return sz.replace('Х','X').replace('х','x').strip().upper()
def key(sku):
    a,_,b = sku.rpartition('-'); return f"{a}-{nz(b)}" if a else sku
EN = {'ЧЕРНЫЙ':'Black','БОРДОВЫЙ':'Burgundy','БЕЛЫЙ':'White','КОРИЧНЕВЫЙ':'Brown','БЕЖЕВЫЙ':'Beige','СЕРЫЙ':'Grey','СИНИЙ':'Blue','ЗЕЛЕНЫЙ':'Green','КРАСНЫЙ':'Red','РОЗОВЫЙ':'Pink','МОЛОЧНЫЙ':'Milk','КОФЕЙНЫЙ':'Coffee','ГОЛУБОЙ':'Light blue','ЖЕЛТЫЙ':'Yellow','ОРАНЖЕВЫЙ':'Orange','ФИОЛЕТОВЫЙ':'Purple','ХАКИ':'Khaki','ГРАФИТОВЫЙ':'Graphite','ШОКОЛАДНЫЙ':'Chocolate','ОЛИВКОВЫЙ':'Olive','ПЕСОЧНЫЙ':'Sand','ИЗУМРУДНЫЙ':'Emerald'}
RU_INT = {'XS':'40','S':'42','M':'44','L':'46','XL':'48','XXL':'50'}
P = {}
for c in src['gtin']:
    if not c['article']: continue
    size = nz(c['size'].split()[0]) if c['size'] else ''
    sku = f"{c['article']}-{size}"
    nm = c['name'].split(',')[0].split(c['article'])[0].strip(' ,')
    col = c['color'].strip()
    P[sku] = dict(sku=sku, article=c['article'], size=size, ru_size=RU_INT.get(size, size if size.isdigit() else ''),
        name=nm, upd_name=nm, color_ru=col.capitalize(), color_en=EN.get(col.upper(), col.capitalize()),
        kind=c['kind'], gender=c['gender'].capitalize() or 'Женский', season='Всесезон', brand='SN Studio',
        composition=c['composition'], manufacturer='ИП Юсупов Даниель Темурович',
        manufacturer_address='414041, Россия, Астраханская обл, г. Астрахань, ул. Балашовская, д. 13, к. 2, кв. 131',
        country='Россия', tnved=c['tnved'], gtin=c['gtin'], barcode='', price=0, retail_price=0,
        freedom_tg='', marking_type='Товары лёгкой промышленности и одежда', ta_category='Товары легкой промышленности', ta_group='')
def get(sku):
    k = key(sku)
    if k not in P:
        a,_,sz = k.rpartition('-')
        P[k] = dict(sku=k, article=a, size=sz, ru_size=RU_INT.get(sz, sz if sz.isdigit() else ''), name='', upd_name='', color_ru='', color_en='', kind='',
            gender='Женский', season='Всесезон', brand='SN Studio', composition='', manufacturer='ИП Юсупов Даниель Темурович',
            manufacturer_address='', country='Россия', tnved='', gtin='', barcode='', price=0, retail_price=0, freedom_tg='',
            marking_type='Товары лёгкой промышленности и одежда', ta_category='Товары легкой промышленности', ta_group='')
    return P[k]
num = lambda v: float(re.sub(r'[^\d.]','', v.replace(',','.')) or 0)
for r in src['freedom'] + src['supply']:
    p = get(f"{r[0]}-{r[20]}")
    p.update({k:v for k,v in dict(name=r[1], freedom_tg=r[2], gender=r[5], composition=r[8], manufacturer=r[15],
        manufacturer_address=r[16].replace('\n',' '), tnved=r[18], color_en=r[19], ru_size=r[21], marking_type=r[23]).items() if v})
    if r[22].startswith('46'): p['gtin'] = r[22]
    elif r[22]: p['barcode'] = r[22]
    if num(r[25]): p['price'] = num(r[25])
for r in src['ta']:
    p = get(r[0])
    p.update({k:v for k,v in dict(name=r[1], ta_category=r[2], ta_group=r[3], gender=r[4], season=r[5], composition=r[7],
        country=r[16], tnved=r[17], color_ru=r[19], ru_size=r[21], barcode=r[22]).items() if v})
    if num(r[24]): p['retail_price'] = num(r[24])
for nm, sku, q, pr in src['upd_names']:
    p = get(sku); p['upd_name'] = nm.split(',')[0].strip()
    m = re.search(r'\(([^,]+),', nm)
    if m and not p['color_ru']: p['color_ru'] = m.group(1)
    if num(pr): p['price'] = num(pr)
for sku, bc in src['shk']:
    if key(sku) in P and re.sub(r'\D','',bc)[-13:]: P[key(sku)]['barcode'] = re.sub(r'\D','',bc)[-13:]
for p in P.values():
    if not p['upd_name']: p['upd_name'] = p['name']
    if not p['retail_price']: p['retail_price'] = p['price']
    if not p['price']: p['price'] = p['retail_price']
# learn kind -> store category from known rows, apply to the rest
for fld in ('freedom_tg','ta_group'):
    m = collections.defaultdict(collections.Counter)
    for p in P.values():
        if p[fld] and p['kind']: m[p['kind']][p[fld]] += 1
    for p in P.values():
        if not p[fld] and p['kind'] in m: p[fld] = m[p['kind']].most_common(1)[0][0]
codes = {}
bc2sku = {key(s): b for s, b in src['shk']}; bc2sku = {b: s for s, b in bc2sku.items()}
for r in src['ff']:
    if r[5]: codes[r[6] or r[5][:31]] = dict(sku=key(r[2]), full=r[5], kiz=r[6] or r[5][:31])
for sku, g, k in src['mark']:
    codes.setdefault(k, dict(sku=key(sku), full='', kiz=k))
for box, bc, full, k in src['chz']:
    if bc in bc2sku: codes.setdefault(k or full[:31], dict(sku=bc2sku[bc], full=full, kiz=k or full[:31]))
prods = sorted(P.values(), key=lambda p: p['sku'])
print(len(prods), 'products;', sum(1 for p in prods if p['price']), 'with price;', sum(1 for p in prods if p['gtin']), 'gtin;', len(codes), 'codes')
print(json.dumps(P.get('870100229-42'), ensure_ascii=False)); print(json.dumps(P.get('190100190-42'), ensure_ascii=False))
json.dump(dict(products=prods, codes=list(codes.values())), open(out,'w'), ensure_ascii=False, indent=0)
