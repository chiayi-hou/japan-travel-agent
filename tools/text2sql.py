"""Read-only Text2SQL tools for the Japanese travel statistics database."""

import json
import re
from pathlib import Path

import duckdb
from agents import (
    ToolGuardrailFunctionOutput,
    function_tool,
    tool_input_guardrail,
)

DATA = Path(__file__).resolve().parents[1] / "data"
MAX_ROWS = 100

# Missing local database must not prevent unrelated weather/booking/event tools from starting.
DB_UNAVAILABLE = 'Travel database unavailable. Restore data/travel.duckdb and data/travel_mappings.json or run scripts/build_database.py.'
try:
    MAPPINGS = json.loads((DATA / 'travel_mappings.json').read_text(encoding='utf-8'))
    db = duckdb.connect(str(DATA / 'travel.duckdb'), read_only=True,
                         config={'enable_external_access': False, 'lock_configuration': True})
except (FileNotFoundError, OSError, ValueError, duckdb.Error):
    MAPPINGS, db = None, None


def _json(value):
    return json.dumps(value, ensure_ascii=False, default=str)


@function_tool
def read_mappings() -> str:
    """Inspect tables, column names, types, and descriptions before generating SQL.

    Use for historical accommodation demand, monthly seasonality, or Japanese
    public holidays. Accommodation demand is a proxy for crowds, not a daily
    crowd forecast. Public holidays do not establish individual store hours.
    The database includes nationwide monthly hotel CPI (2019–2025), not actual hotel quotes.
    It does not contain live flight/hotel prices or weather.
    Call get_enum_values when exact categorical values are needed.
    """
    if MAPPINGS is None: return _json({"error": DB_UNAVAILABLE})
    return _json([
        {
            "table": table["table"],
            "description": table["description"],
            "columns": [
                {
                    "name": col["name"],
                    "type": col["type"],
                    "description": col["description"],
                    "is_enum": "enum_values" in col,
                }
                for col in table["columns"]
            ],
        }
        for table in MAPPINGS["tables"]
    ])


@function_tool
def get_enum_values(table: str, column: str) -> str:
    """Get exact valid values of a categorical column before filtering on it.

    Args:
        table: Table or view name, e.g. accommodation_monthly.
        column: Column name, e.g. prefecture or accommodation_type.
    """
    if MAPPINGS is None: return _json({"error": DB_UNAVAILABLE})
    match = next((t for t in MAPPINGS["tables"] if t["table"] == table), None)
    if match is None:
        return _json({"error": f"Unknown table {table!r}. Call read_mappings."})
    col = next((c for c in match["columns"] if c["name"] == column), None)
    if col is None or "enum_values" not in col:
        return _json({"error": f"{column!r} is not an enum column in {table!r}."})
    return _json({"table": table, "column": column, "enum_values": col["enum_values"]})


@tool_input_guardrail
def no_na_strings(data) -> ToolGuardrailFunctionOutput:
    """Reject comparisons to the string 'NA'; missing values are SQL NULL."""
    query = json.loads(data.context.tool_arguments or "{}").get("query", "")
    if re.search(r"[!=<>]+\s*'NA'", query, re.IGNORECASE):
        return ToolGuardrailFunctionOutput.reject_content(
            "Missing values are NULL, not 'NA'. Use IS NULL or IS NOT NULL."
        )
    return ToolGuardrailFunctionOutput.allow()


@function_tool(tool_input_guardrails=[no_na_strings])
def run_sql(query: str) -> str:
    """Execute a single read-only DuckDB SELECT query on travel statistics.

    Prefer accommodation_monthly for overall demand. Never sum the 'all'
    accommodation category with individual types or sum occupancy rates.
    Treat 2020–2022 as atypical pandemic years. Use appropriate recent years
    for normal seasonal comparisons and report the years used. Missing values
    are not zero. For room occupancy use AVG(room_occupancy_pct) FROM
    accommodation_monthly WHERE prefecture = 'Tokyo' AND year BETWEEN 2023
    AND 2025 AND month IN (1,12) GROUP BY month, with month in SELECT.
    For prices use AVG(relative_price_index) FROM hotel_price_index with the
    same year/month filters; aggregate separately. Rates are already 0–100.
    SQL NULL is not the string 'NA'. If a query fails, correct it once if clear.
    Check holiday coverage before concluding a date is not a
    holiday. Return aggregates rather than raw rows whenever possible.

    Args:
        query: One DuckDB SELECT query (including SELECT with a CTE).
    """
    return _json(execute_select(query))


def execute_select(query: str, parameters=None) -> dict:
    """Shared read-only executor for model-generated and fixed, parameterized SQL."""
    if db is None: return {"error": DB_UNAVAILABLE}
    if re.search(r"[!=<>]+\s*'NA'", query, re.IGNORECASE):
        return {"error": "Missing values are NULL, not 'NA'. Use IS NULL or IS NOT NULL."}
    with db.cursor() as cursor:
        try:
            statements = cursor.extract_statements(query)
            if len(statements) != 1 or statements[0].type != duckdb.StatementType.SELECT:
                return {"error": "Only a single SELECT statement is permitted."}
            cursor.execute(query, parameters) if parameters is not None else cursor.execute(query)
            rows = cursor.fetchmany(MAX_ROWS + 1)
            columns = [c[0] for c in cursor.description or []]
        except duckdb.Error as e:
            return {"error": str(e)}
    return {"columns": columns, "rows": rows[:MAX_ROWS], "truncated": len(rows) > MAX_ROWS}


@function_tool
def compare_monthly_accommodation(month_a: int, month_b: int, prefecture: str, first_year: int = 2023, last_year: int = 2025) -> str:
    """Compare historical nationwide relative accommodation price index and prefecture room occupancy for two months.

    Use this for two-month comparisons of both measures. Month numbers are 1–12; prefecture is the exact mapped English name (e.g. Tokyo). Reference years default to 2023–2025. Two independent read-only parameterized aggregates; missing observations are not zero. Not live quotes or daily crowd predictions. For other historical questions use read_mappings/get_enum_values/run_sql.
    """
    from runtime.local_statistics import PRICE_SQL, OCCUPANCY_SQL
    if MAPPINGS is None: return _json({'error': DB_UNAVAILABLE})
    names = next((c.get('enum_values', []) for t in MAPPINGS['tables'] if t['table'] == 'accommodation_monthly' for c in t['columns'] if c['name'] == 'prefecture'), [])
    if not (1 <= month_a <= 12 and 1 <= month_b <= 12 and month_a != month_b and 2019 <= first_year <= last_year <= 2025 and prefecture in names):
        return _json({'error': 'Use two distinct months 1–12, a mapped prefecture, and reference years 2019–2025.'})
    spec = {'months': [month_a, month_b], 'prefecture': prefecture, 'first_year': first_year, 'last_year': last_year}
    params = [first_year, last_year, month_a, month_b]
    prices = execute_select(PRICE_SQL, params)
    occupancy = execute_select(OCCUPANCY_SQL, params + [prefecture])
    return _json({'scope': spec, 'price_index_sql_result': prices, 'room_occupancy_sql_result': occupancy,
                  'queries': [{'query': PRICE_SQL, 'parameters': params}, {'query': OCCUPANCY_SQL, 'parameters': params + [prefecture]}],
                  'source': 'local travel.duckdb; nationwide price index, prefecture occupancy',
                  'status': 'error' if prices.get('error') and occupancy.get('error') else 'partial' if prices.get('error') or occupancy.get('error') else 'ok'})
