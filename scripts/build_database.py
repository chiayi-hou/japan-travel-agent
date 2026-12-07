"""Build travel.duckdb and travel_mappings.json once, offline. No LLM calls required."""
import argparse
import csv
import re
import json
import unicodedata
from datetime import datetime
from pathlib import Path

import pandas as pd
from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parents[1] if Path(__file__).parent.name == 'scripts' else Path(__file__).resolve().parent
PREFECTURES = '''Hokkaido Aomori Iwate Miyagi Akita Yamagata Fukushima Ibaraki Tochigi Gunma Saitama Chiba Tokyo Kanagawa Niigata Toyama Ishikawa Fukui Yamanashi Nagano Gifu Shizuoka Aichi Mie Shiga Kyoto Osaka Hyogo Nara Wakayama Tottori Shimane Okayama Hiroshima Yamaguchi Tokushima Kagawa Ehime Kochi Fukuoka Saga Nagasaki Kumamoto Oita Miyazaki Kagoshima Okinawa'''.split()
TYPES = {'旅館':'ryokan', 'リゾートホテル':'resort_hotel', 'ビジネスホテル':'business_hotel', 'シティホテル':'city_hotel', '簡易宿所':'simple_lodging', '会社・団体の宿泊所':'company_group_lodging'}
METRICS = {1:'establishments',4:'guest_nights',5:'guests',6:'bed_utilization_pct',7:'rooms_used',8:'room_occupancy_pct'}
FIELDS = ['establishments','guest_nights','foreign_guest_nights','guests','foreign_guests','bed_utilization_pct','rooms_used','room_occupancy_pct']
HOLIDAYS = dict(zip(['元日','成人の日','建国記念の日','天皇誕生日','春分の日','昭和の日','憲法記念日','みどりの日','こどもの日','海の日','山の日','敬老の日','秋分の日','スポーツの日','体育の日','体育の日（スポーツの日）','文化の日','勤労感謝の日','休日','休日（祝日扱い）','即位礼正殿の儀','大喪の礼','結婚の儀'], ['New Year’s Day','Coming of Age Day','National Foundation Day','Emperor’s Birthday','Vernal Equinox Day','Showa Day','Constitution Memorial Day','Greenery Day','Children’s Day','Marine Day','Mountain Day','Respect for the Aged Day','Autumnal Equinox Day','Sports Day','Sports Day','Sports Day','Culture Day','Labor Thanksgiving Day','Statutory holiday','Statutory holiday (treated as public holiday)','Enthronement Ceremony','Imperial Funeral','Imperial Wedding']))

def norm(v):
    return re.sub(r'\s+', '', unicodedata.normalize('NFKC', str(v or '')))

def parse_period(rows):
    for row in rows[:15]:
        label = norm(row[0])
        m = re.fullmatch(r'(令和|平成)(元|\d+)年(\d+)月', label)
        if m:
            era, year, month = m.groups()
            return {'令和':2018,'平成':1988}[era] + (1 if year=='元' else int(year)), int(month)
        m = re.fullmatch(r'(20\d{2})年(\d+)月', label)
        if m:
            return tuple(map(int,m.groups()))
    raise ValueError('Cannot identify year/month from sheet')

def number(v):
    if v is None or str(v).strip() in ('','-','－','—','…','***','*','X','x','×'): return None
    return float(str(v).replace(',',''))

def read_accommodation(path):
    wb = load_workbook(path, read_only=True, data_only=True)
    records = {}
    seen = set()
    try:
        for sheet in wb:
            match = re.fullmatch(r'第(\d+)表\((\d+)月\)', norm(sheet.title))
            if not match: continue
            table, sheet_month = map(int, match.groups())
            if table not in METRICS: continue
            rows = list(sheet.values)
            year, month = parse_period(rows)
            if month != sheet_month: raise ValueError(f'{sheet.title}: month mismatch')
            if (year,month,table) in seen: raise ValueError(f'Duplicate sheet: {sheet.title}')
            seen.add((year,month,table))
            metric = METRICS[table]
            # Find the six accommodation type columns from their labels,
            # rather than assuming the same column offsets across years.
            candidates = [(i, row) for i,row in enumerate(rows[:15]) if sum(norm(v) in TYPES for v in row)>=6]
            if len(candidates)!=1: raise ValueError(f'{sheet.title}: unexpected accommodation headers')
            header_i, header = candidates[0]
            type_cols = [(j,TYPES[norm(v)]) for j,v in enumerate(header) if norm(v) in TYPES]
            expected = 12 if table in (4,5) else 6
            if len(type_cols)!=expected: raise ValueError(f'{sheet.title}: expected {expected} type columns')
            # Table 4/5 repeat the six types for foreign guest counts.
            total_label = {1:'総数',4:'延べ宿泊者数',5:'実宿泊者数',6:'定員稼働率',7:'利用客室数',8:'客室稼働率'}[table]
            if not any(norm(row[1]).startswith(total_label) for row in rows[:header_i+1]):
                raise ValueError(f'{sheet.title}: unexpected total column')
            cols = [(1,'all',metric)]
            cols += [(j,t,metric if i<6 else 'foreign_'+metric) for i,(j,t) in enumerate(type_cols)]
            if table in (4,5):
                foreign = '外国人延べ宿泊者数' if table==4 else '外国人実宿泊者数'
                foreign_cols = {j for row in rows[:header_i+1] for j,v in enumerate(row) if j>0 and foreign in norm(v)}
                if len(foreign_cols)!=1: raise ValueError(f'{sheet.title}: unexpected foreign total column')
                cols.append((foreign_cols.pop(),'all','foreign_'+metric))
            codes = set()
            for row in rows[header_i+1:]:
                m = re.fullmatch(r'(\d{2})(.+[都道府県])', norm(row[0]))
                if not m: continue
                code, name = m.groups()
                if not 1<=int(code)<=47: continue
                if code in codes: raise ValueError(f'{sheet.title}: duplicate prefecture {code}')
                codes.add(code)
                for col,typ,field in cols:
                    key = (year,month,code,typ)
                    record = records.setdefault(key,dict(year=year,month=month,prefecture_code=code,prefecture=PREFECTURES[int(code)-1],prefecture_ja=name,accommodation_type=typ,source_file=path.name))
                    record[field] = number(row[col])
            if len(codes)!=47: raise ValueError(f'{sheet.title}: expected 47 prefectures, found {len(codes)}')
        if not seen: raise ValueError(f'{path}: no matching sheets')
        for year,month in {(y,m) for y,m,t in seen}:
            missing = set(METRICS)-{t for y,m,t in seen if (y,m)==(year,month)}
            if missing: raise ValueError(f'{path}: {year}-{month:02} missing tables {missing}')
        print(path.name, sorted({y for y,m,t in seen}), len(seen),'sheets',len(records),'rows')
        return list(records.values())
    finally: wb.close()

def read_holidays(path):
    with path.open(encoding='cp932',newline='') as f:
        reader=csv.reader(f); header=next(reader)
        if header!=['国民の祝日・休日月日','国民の祝日・休日名称']: raise ValueError('Unexpected holiday CSV header')
        return [(datetime.strptime(d,'%Y/%m/%d').date().isoformat(),name,HOLIDAYS.get(name)) for d,name in reader if d]

# Metadata is deliberately authored rather than generated by a model.
DESCRIPTIONS = {
    'year': 'Gregorian calendar year of the monthly survey.',
    'month': 'Calendar month (1 through 12).',
    'prefecture_code': 'Two-digit Japanese prefecture code, including leading zero.',
    'prefecture': 'English prefecture name.',
    'prefecture_ja': 'Japanese prefecture name.',
    'accommodation_type': 'Accommodation category; all is the overall total, not an additional category to sum.',
    'establishments': 'Number of accommodation establishments reported in the survey.',
    'guest_nights': 'Total guest nights, counting each guest for each night stayed; not unique visitors.',
    'foreign_guest_nights': 'Guest nights attributed to foreign guests as defined by the source survey.',
    'guests': 'Number of guests reported by accommodation establishments; not deduplicated across establishments.',
    'foreign_guests': 'Number of foreign guests reported by establishments; not deduplicated across establishments.',
    'bed_utilization_pct': 'Bed capacity utilization rate on a 0–100 percentage scale.',
    'rooms_used': 'Number of occupied room nights reported in the month.',
    'room_occupancy_pct': 'Room occupancy rate on a 0–100 percentage scale; a proxy for lodging demand, not measured crowd density.',
    'source_file': 'Filename of the original accommodation statistics workbook.',
    'date': 'Calendar date of the Japanese statutory holiday.',
    'holiday_name_ja': 'Original Japanese holiday name.',
    'holiday_name_en': 'English holiday name where a translation is available; NULL otherwise.',
}
ENUM_COLUMNS = {'year', 'month', 'prefecture_code', 'prefecture', 'prefecture_ja',
                'accommodation_type', 'holiday_name_ja', 'holiday_name_en'}
TABLE_DESCRIPTIONS = {
    'accommodation_statistics': 'Monthly prefecture-level accommodation statistics, one row per year, month, prefecture and accommodation type. Never sum all together with individual types. NULL means unavailable, not zero. Rates should not be summed. Pandemic years 2020–2022 are atypical.',
    'accommodation_monthly': 'View of accommodation_statistics restricted to the all category, one row per prefecture and month. Prefer this view for overall lodging demand and seasonality. Monthly values cannot establish daily or attraction-level crowd levels.',
    'public_holidays': 'Official Japanese statutory holidays, one row per date. Does not cover every school holiday, festival or non-statutory vacation period. Missing future dates beyond coverage are unknown, not necessarily non-holidays.',
}

def write_mappings(db, path):
    tables = []
    for table, description in TABLE_DESCRIPTIONS.items():
        columns = []
        for name, dtype, *_ in db.execute(f'DESCRIBE {table}').fetchall():
            column = {'name': name, 'type': dtype, 'description': DESCRIPTIONS[name]}
            if name in ENUM_COLUMNS:
                column['enum_values'] = [row[0] for row in db.execute(
                    f'SELECT DISTINCT "{name}" FROM {table} WHERE "{name}" IS NOT NULL ORDER BY 1'
                ).fetchall()]
            columns.append(column)
        tables.append({'table': table, 'description': description, 'columns': columns})
    path.write_text(json.dumps({'tables': tables}, indent=2, ensure_ascii=False, default=str), encoding='utf-8')


def build(files, holidays, output, mappings):
    import duckdb
    records = [r for p in files for r in read_accommodation(p)]
    keys = [(r['year'], r['month'], r['prefecture_code'], r['accommodation_type']) for r in records]
    if len(keys) != len(set(keys)):
        raise ValueError('Duplicate year/month/prefecture/type across input files')
    holiday_rows = read_holidays(holidays)
    output.parent.mkdir(parents=True, exist_ok=True)
    mappings.parent.mkdir(parents=True, exist_ok=True)
    temp = output.with_suffix('.tmp.duckdb')
    temp_mapping = mappings.with_suffix('.tmp.json')
    temp.unlink(missing_ok=True)
    temp_mapping.unlink(missing_ok=True)
    fields = ['year','month','prefecture_code','prefecture','prefecture_ja','accommodation_type',*FIELDS,'source_file']
    df = pd.DataFrame.from_records(records, columns=fields)
    holiday_df = pd.DataFrame(holiday_rows, columns=['date','holiday_name_ja','holiday_name_en'])
    db = duckdb.connect(str(temp))
    try:
        db.register('accommodation_df', df)
        db.register('holiday_df', holiday_df)
        metric_columns = ', '.join(f'CAST({f} AS {"DOUBLE" if f.endswith("_pct") else "BIGINT"}) AS {f}' for f in FIELDS)
        db.execute(f'''CREATE TABLE accommodation_statistics AS SELECT
            CAST(year AS INTEGER) AS year, CAST(month AS INTEGER) AS month,
            prefecture_code, prefecture, prefecture_ja, accommodation_type,
            {metric_columns}, source_file FROM accommodation_df''')
        db.execute('ALTER TABLE accommodation_statistics ADD PRIMARY KEY (year, month, prefecture_code, accommodation_type)')
        db.execute('''CREATE TABLE public_holidays AS SELECT CAST(date AS DATE) AS date,
            holiday_name_ja, holiday_name_en FROM holiday_df''')
        db.execute('ALTER TABLE public_holidays ADD PRIMARY KEY (date)')
        db.execute("CREATE VIEW accommodation_monthly AS SELECT * FROM accommodation_statistics WHERE accommodation_type = 'all'")
        print('Accommodation by year (year, months, rows):', db.execute('SELECT year, COUNT(DISTINCT month), COUNT(*) FROM accommodation_statistics GROUP BY year ORDER BY year').fetchall())
        print('Holidays (count, first, last):', db.execute('SELECT COUNT(*), MIN(date), MAX(date) FROM public_holidays').fetchone())
        for year in range(2019, 2026):
            present = {m for y,m,_,_ in keys if y == year}
            missing = sorted(set(range(1,13)) - present)
            if missing:
                print(f'WARNING: {year} missing months: {missing}')
        write_mappings(db, temp_mapping)
    finally:
        db.close()
    temp.replace(output)
    temp_mapping.replace(mappings)
    print('Created', output)
    print('Created', mappings)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Build the travel DuckDB and schema mappings offline.')
    parser.add_argument('--accommodation-dir', type=Path, default=ROOT/'data/raw/accommodation')
    parser.add_argument('--holidays', type=Path, default=None)
    parser.add_argument('--output', type=Path, default=ROOT/'data/travel.duckdb')
    parser.add_argument('--mappings', type=Path, default=None)
    args = parser.parse_args()
    holidays = args.holidays or ROOT/'data/raw/public_holidays.csv'
    if args.holidays is None and not holidays.exists():
        holidays = ROOT/'data/raw/syukujitsu.csv'
    mappings = args.mappings or args.output.with_name('travel_mappings.json')
    files = sorted(p for p in args.accommodation_dir.glob('*.xlsx') if not p.name.startswith('~$'))
    if not files:
        parser.error(f'No .xlsx files found in {args.accommodation_dir}')
    if not holidays.is_file():
        parser.error(f'Holiday CSV not found: {holidays}')
    build(files, holidays, args.output, mappings)
