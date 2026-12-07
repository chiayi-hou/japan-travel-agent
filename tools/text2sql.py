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
    are not zero. Check holiday coverage before concluding a date is not a
    holiday. Return aggregates rather than raw rows whenever possible.

    Args:
        query: One DuckDB SELECT query (including SELECT with a CTE).
    """
    if db is None: return _json({"error": DB_UNAVAILABLE})
    with db.cursor() as cursor:
        try:
            statements = cursor.extract_statements(query)
            if len(statements) != 1 or statements[0].type != duckdb.StatementType.SELECT:
                return _json({"error": "Only a single SELECT statement is permitted."})
            cursor.execute(query)
            rows = cursor.fetchmany(MAX_ROWS + 1)
            columns = [c[0] for c in cursor.description or []]
        except duckdb.Error as e:
            return _json({"error": str(e)})
    return _json({"columns": columns, "rows": rows[:MAX_ROWS], "truncated": len(rows) > MAX_ROWS})
