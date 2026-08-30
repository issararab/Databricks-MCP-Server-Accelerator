"""
Automatic chart generation from Genie query results.

Given the structured result of a Genie question (see server/genie_client.py),
this module picks a sensible chart type from the shape of the data and renders
it to a temporary PNG for upload to a chat surface.
"""

import os
import tempfile
from typing import Any

import matplotlib.pyplot as plt

# Chart types the heuristic can choose between.
_CHART_TYPE_LINE: str = "line"
_CHART_TYPE_PIE: str = "pie"
_CHART_TYPE_BAR: str = "bar"

# Column-name fragments that mark a column as date-like (drives line charts).
_DATE_LIKE_COLUMN_KEYWORDS: tuple[str, ...] = ("date", "month", "year", "time", "day")

# Number of leading rows sampled when testing whether a column is numeric.
_NUMERIC_SAMPLE_ROW_COUNT: int = 5

# A pie chart stays readable only with few slices; above this we use bars.
_MAX_PIE_UNIQUE_LABELS: int = 5

_FIGURE_SIZE_INCHES: tuple[int, int] = (10, 5)
_CHART_DPI: int = 150
_X_TICK_ROTATION_DEGREES: int = 20

# Chart titles are truncated to stay readable in chat clients.
_MAX_CHART_TITLE_LENGTH: int = 80


def _extract_first_query_result_table(
    result: dict[str, Any],
) -> tuple[list[str], list[list[Any]]] | None:
    """
    Extract the first non-empty query result table from a Genie response.

    Args:
        result: Structured Genie result (from genie_client.ask_genie).

    Returns:
        (column_names, rows) for the first attachment that has both a schema
        and data, or None when no query result contains a usable table.
    """

    query_results = result.get("query_results", [])

    for query_result in query_results:
        statement_response = query_result.get("result", {}).get("statement_response", {})

        manifest = statement_response.get("manifest", {})
        schema = manifest.get("schema", {})
        columns_meta = schema.get("columns", [])

        rows = statement_response.get("result", {}).get("data_array", [])

        if not columns_meta or not rows:
            continue

        columns = [column["name"] for column in columns_meta]

        return columns, rows

    return None


def _is_numeric(value: Any) -> bool:
    """Return True when the value can be interpreted as a number."""
    try:
        float(value)
        return True
    except Exception:
        return False


def _is_date_like(column_name: str) -> bool:
    """Return True when the column name suggests a date/time dimension."""
    lowered_name = column_name.lower()

    return any(keyword in lowered_name for keyword in _DATE_LIKE_COLUMN_KEYWORDS)


def _find_chart_columns(
    columns: list[str],
    rows: list[list[Any]],
) -> tuple[int, int, str] | None:
    """
    Detect the best chart type and the columns to plot.

    Heuristic: the first numeric column becomes the value axis; the first
    other column becomes the label axis. A date-like label yields a line
    chart, few unique labels a pie chart, anything else a bar chart.

    Args:
        columns: Column names from the query result schema.
        rows: Data rows matching those columns.

    Returns:
        (label_index, value_index, chart_type) or None when no numeric or
        label column can be identified.
    """

    label_index = None
    value_index = None

    # Find the value (numeric) column.
    for index, _column_name in enumerate(columns):
        if all(_is_numeric(row[index]) for row in rows[:_NUMERIC_SAMPLE_ROW_COUNT]):
            value_index = index
            break

    if value_index is None:
        return None

    # Find the label (dimension) column.
    for index, column_name in enumerate(columns):
        if index == value_index:
            continue

        label_index = index

        if _is_date_like(column_name):
            return index, value_index, _CHART_TYPE_LINE

        break

    if label_index is None:
        return None

    unique_label_count = len(set(str(row[label_index]) for row in rows))

    if unique_label_count <= _MAX_PIE_UNIQUE_LABELS:
        return label_index, value_index, _CHART_TYPE_PIE

    return label_index, value_index, _CHART_TYPE_BAR


def _build_generic_chart(
    labels: list[str],
    values: list[float],
    chart_type: str,
    title: str,
    x_label: str,
    y_label: str,
    output_path: str,
) -> None:
    """
    Render a chart image with matplotlib.

    Args:
        labels: Values for the label (x) axis.
        values: Values for the value (y) axis.
        chart_type: One of "line", "pie", "bar"; anything else falls back to
            horizontal bars.
        title: Chart title.
        x_label: Label-axis caption (unused for pie charts).
        y_label: Value-axis caption (unused for pie charts).
        output_path: Where the PNG is written.
    """

    figure, axes = plt.subplots(figsize=_FIGURE_SIZE_INCHES)

    if chart_type == _CHART_TYPE_LINE:
        axes.plot(labels, values, marker="o")

    elif chart_type == _CHART_TYPE_PIE:
        axes.pie(
            values,
            labels=labels,
            autopct="%1.1f%%",
        )

    elif chart_type == _CHART_TYPE_BAR:
        axes.bar(labels, values)

    else:
        axes.barh(labels, values)

    axes.set_title(title)

    # Pie charts have no axes to label.
    if chart_type != _CHART_TYPE_PIE:
        axes.set_xlabel(x_label)
        axes.set_ylabel(y_label)

    plt.xticks(rotation=_X_TICK_ROTATION_DEGREES)

    plt.tight_layout()
    plt.savefig(output_path, dpi=_CHART_DPI)
    plt.close(figure)


def build_chart_from_result(
    result: dict[str, Any],
    title: str = "Genie Chart",
) -> str | None:
    """
    Automatically generate a chart from Genie query results.

    Steps:
        1. Extract the first usable table from the result.
        2. Pick chart type and columns heuristically.
        3. Render a PNG to a unique temporary file.

    Args:
        result: Structured Genie result (from genie_client.ask_genie).
        title: Chart title.

    Returns:
        Path of the generated PNG, or None when the result has no chartable
        table. The caller owns the file and removes it after use.
    """

    table = _extract_first_query_result_table(result)

    if not table:
        print(">>> No query result table found")
        return None

    columns, rows = table

    chart_info = _find_chart_columns(
        columns,
        rows,
    )

    if not chart_info:
        print(">>> Could not determine chart columns")
        return None

    label_index, value_index, chart_type = chart_info

    labels = [str(row[label_index]) for row in rows]

    values = [float(row[value_index]) for row in rows]

    # Unique file per chart: a fixed name would let concurrent questions
    # overwrite each other's charts before they are uploaded.
    file_descriptor, output_path = tempfile.mkstemp(prefix="genie_chart_", suffix=".png")
    os.close(file_descriptor)

    _build_generic_chart(
        labels=labels,
        values=values,
        chart_type=chart_type,
        title=title,
        x_label=columns[label_index],
        y_label=columns[value_index],
        output_path=output_path,
    )

    print(">>> Generated chart type:", chart_type)

    return output_path


def extract_chart_title(result: dict[str, Any]) -> str | None:
    """
    Extract a clean chart title from the Genie text response.

    Uses the first meaningful line of the answer instead of the raw user
    question, skipping the style-prompt section headings.

    Args:
        result: Structured Genie result (from genie_client.ask_genie).

    Returns:
        A title truncated to a chat-friendly length, or None when the answer
        has no usable line.
    """

    text = result.get("text", "")

    ignored_lines = {
        "executive summary",
        "key metrics",
        "business interpretation",
        "suggested follow-up questions",
        "suggested follow-up question",
    }

    for line in text.splitlines():
        line = line.strip().replace("*", "")

        if not line:
            continue

        if line.lower() in ignored_lines:
            continue

        return line[:_MAX_CHART_TITLE_LENGTH]

    return None
