"""Incrementally add nationwide monthly Japanese hotel CPI to travel.duckdb."""
import csv
import json
import math
import re
import shutil
import tempfile
from datetime import datetime
from pathlib import Path
from statistics import mean

ROOT = Path(__file__).resolve().parent
if ROOT.name == 'scripts':
    ROOT = ROOT.parent
DATA = ROOT / 'data'
TABLE = 'hotel_price_index'
START_YEAR, END_YEAR = 2019, 2025
DESCRIPTIONS = {
    'year': 'Gregorian calendar year.',
    'month': 'Calendar month (1 through 12).',
    'hotel_cpi': 'Nationwide Japan hotel charges CPI, item 9300, 2020 base = 100; not a price in yen.',
    'annual_avg_cpi': 'Arithmetic mean of the twelve monthly hotel CPI values in the same year.',
    'relative_price_index': 'Monthly hotel CPI divided by its annual average times 100. Above 100 means above that year’s average; not a future price forecast.',
}


def read_cpi(path):
    with path.open(encoding='cp932', newline='') as f:
        rows = list(csv.reader(f))
    header = next((r for r in rows if r and 'Group/Item code' in r[0]), None)
    if header is None or header.count('9300') != 1:
        raise ValueError('Expected exactly one CPI item code 9300')
    idx = header.index('9300')
    values = {}
    for row in rows:
        if not row or not re.fullmatch(r'\d{6}', row[0]):
            continue
        year, month = int(row[0][:4]), int(row[0][4:])
        if not START_YEAR <= year <= END_YEAR or not 1 <= month <= 12:
            continue
        key = year, month
        if key in values:
            raise ValueError(f'Duplicate CPI month: {key}')
        value = float(row[idx])
        if not math.isfinite(value) or value <= 0:
            raise ValueError(f'Invalid CPI for {key}: {value}')
        values[key] = value
    expected = {(y,m) for y in range(START_YEAR, END_YEAR+1) for m in range(1,13)}
    if set(values) != expected:
        raise ValueError(f'Missing CPI months: {sorted(expected - set(values))}')
    averages = {y: mean(values[y,m] for m in range(1,13)) for y in range(START_YEAR,END_YEAR+1)}
    return [(y,m,v,averages[y],100*v/averages[y]) for (y,m),v in sorted(values.items())]


def main():
    import duckdb
    source = DATA / 'raw' / 'zmi2020a.csv'
    db_path = DATA / 'travel.duckdb'
    mapping_path = DATA / 'travel_mappings.json'
    for p in (source, db_path, mapping_path):
        if not p.is_file():
            raise FileNotFoundError(p)
    if Path(str(db_path)+'.wal').exists():
        raise RuntimeError('DuckDB WAL exists. Stop app.py and close all database connections before retrying.')
    rows = read_cpi(source)
    mappings = json.loads(mapping_path.read_text(encoding='utf-8'))
    if not isinstance(mappings.get('tables'), list):
        raise ValueError('Unexpected mappings format')
    stamp = datetime.now().strftime('%Y%m%d_%H%M%S_%f')
    backup = DATA / 'backups' / stamp
    backup.mkdir(parents=True)
    shutil.copy2(db_path, backup / db_path.name)
    shutil.copy2(mapping_path, backup / mapping_path.name)
    print('Backups:', backup)
    # Work on a copy, leaving the original untouched until validation passes.
    with tempfile.TemporaryDirectory(prefix='cpi_', dir=DATA) as tmp:
        temp_db = Path(tmp) / db_path.name
        temp_mapping = Path(tmp) / mapping_path.name
        shutil.copy2(backup / db_path.name, temp_db)
        db = duckdb.connect(str(temp_db))
        try:
            existing = ['accommodation_statistics', 'accommodation_monthly', 'public_holidays']
            before = {t: db.execute(f'SELECT COUNT(*) FROM {t}').fetchone()[0] for t in existing}
            db.execute('BEGIN TRANSACTION')
            db.execute('DROP TABLE IF EXISTS hotel_price_index')
            db.execute('''CREATE TABLE hotel_price_index (
                year INTEGER NOT NULL, month INTEGER NOT NULL CHECK (month BETWEEN 1 AND 12),
                hotel_cpi DOUBLE NOT NULL, annual_avg_cpi DOUBLE NOT NULL,
                relative_price_index DOUBLE NOT NULL, PRIMARY KEY(year, month))''')
            db.executemany('INSERT INTO hotel_price_index VALUES (?, ?, ?, ?, ?)', rows)
            columns = []
            for name, dtype, *_ in db.execute('DESCRIBE hotel_price_index').fetchall():
                col = {'name': name, 'type': dtype, 'description': DESCRIPTIONS[name]}
                if name in ('year','month'):
                    col['enum_values'] = [r[0] for r in db.execute(f'SELECT DISTINCT {name} FROM hotel_price_index ORDER BY 1').fetchall()]
                columns.append(col)
            entry = {'table': TABLE, 'description': 'Nationwide monthly Japanese hotel charges CPI (item 9300, 2020 base), 2019–2025. Prefer 2023–2025 for recent seasonal comparisons; 2020–2022 are atypical. Average relative_price_index by month across selected years. Not city-level, hotel-specific, daily, live prices or predictions. Use only to prioritize candidate months, not to rule out other dates.', 'columns': columns}
            mappings['tables'] = [t for t in mappings['tables'] if t['table'] != TABLE] + [entry]
            after = {t: db.execute(f'SELECT COUNT(*) FROM {t}').fetchone()[0] for t in existing}
            if before != after or db.execute('SELECT COUNT(*) FROM hotel_price_index').fetchone()[0] != len(rows):
                raise RuntimeError('Row count validation failed')
            print('Original tables unchanged (row counts):', after)
            print('CPI by year:', db.execute('SELECT year, COUNT(*), ROUND(AVG(hotel_cpi),2) FROM hotel_price_index GROUP BY year ORDER BY year').fetchall())
            print('Seasonality (2023–2025):', db.execute('SELECT month, ROUND(AVG(relative_price_index),2) FROM hotel_price_index WHERE year BETWEEN 2023 AND 2025 GROUP BY month ORDER BY month').fetchall())
            db.execute('COMMIT')
            db.execute('CHECKPOINT')
            temp_mapping.write_text(json.dumps(mappings, indent=2, ensure_ascii=False)+'\n', encoding='utf-8')
        finally:
            db.close()
        try:
            temp_db.replace(db_path)
            temp_mapping.replace(mapping_path)
        except Exception:
            shutil.copy2(backup / db_path.name, db_path)
            shutil.copy2(backup / mapping_path.name, mapping_path)
            raise
    print(f'Added {len(rows)} CPI rows to {db_path}')
    print('Updated', mapping_path)


if __name__ == '__main__':
    main()
