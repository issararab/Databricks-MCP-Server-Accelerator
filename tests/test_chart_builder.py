"""Unit tests for server/chart_builder.py: chart heuristics and rendering."""

import os
from typing import Any

from server.chart_builder import (
    _extract_first_query_result_table,
    _find_chart_columns,
    _is_date_like,
    _is_numeric,
    build_chart_from_result,
    extract_chart_title,
)


def _make_genie_result(columns: list[str], rows: list[list[Any]]) -> dict[str, Any]:
    """Build a Genie result dict with one query-result table."""
    return {
        "query_results": [
            {
                "result": {
                    "statement_response": {
                        "manifest": {"schema": {"columns": [{"name": name} for name in columns]}},
                        "result": {"data_array": rows},
                    }
                }
            }
        ]
    }


class TestIsNumeric:
    def test_accepts_int_float_and_numeric_strings(self) -> None:
        assert _is_numeric(3)
        assert _is_numeric(3.5)
        assert _is_numeric("42")
        assert _is_numeric("-1.5")

    def test_rejects_non_numeric_values(self) -> None:
        assert not _is_numeric("EMEA")
        assert not _is_numeric(None)
        assert not _is_numeric("")


class TestIsDateLike:
    def test_detects_date_keywords_case_insensitively(self) -> None:
        assert _is_date_like("order_date")
        assert _is_date_like("Month")
        assert _is_date_like("fiscal_YEAR")
        assert _is_date_like("event_time")
        assert _is_date_like("day_of_week")

    def test_rejects_plain_dimensions(self) -> None:
        assert not _is_date_like("region")
        assert not _is_date_like("revenue")


class TestFindChartColumns:
    def test_date_label_yields_line_chart(self) -> None:
        columns = ["order_date", "revenue"]
        rows = [["2026-01", "10"], ["2026-02", "20"]]
        assert _find_chart_columns(columns, rows) == (0, 1, "line")

    def test_few_unique_labels_yield_pie_chart(self) -> None:
        columns = ["region", "revenue"]
        rows = [["EMEA", "10"], ["AMER", "20"], ["APAC", "30"]]
        assert _find_chart_columns(columns, rows) == (0, 1, "pie")

    def test_many_unique_labels_yield_bar_chart(self) -> None:
        columns = ["region", "revenue"]
        rows = [[f"region_{index}", str(index)] for index in range(6)]
        assert _find_chart_columns(columns, rows) == (0, 1, "bar")

    def test_no_numeric_column_returns_none(self) -> None:
        columns = ["region", "country"]
        rows = [["EMEA", "DE"], ["AMER", "US"]]
        assert _find_chart_columns(columns, rows) is None

    def test_all_numeric_single_column_returns_none(self) -> None:
        assert _find_chart_columns(["revenue"], [["10"], ["20"]]) is None


class TestExtractFirstQueryResultTable:
    def test_extracts_columns_and_rows(self) -> None:
        result = _make_genie_result(["region", "revenue"], [["EMEA", "10"]])
        assert _extract_first_query_result_table(result) == (
            ["region", "revenue"],
            [["EMEA", "10"]],
        )

    def test_returns_none_without_query_results(self) -> None:
        assert _extract_first_query_result_table({"query_results": []}) is None

    def test_skips_empty_tables(self) -> None:
        empty = _make_genie_result(["region"], [])
        assert _extract_first_query_result_table(empty) is None


class TestBuildChartFromResult:
    def test_renders_png_to_unique_paths(self) -> None:
        result = _make_genie_result(
            ["region", "revenue"],
            [[f"region_{index}", str(index)] for index in range(6)],
        )

        first_path = build_chart_from_result(result, title="First")
        second_path = build_chart_from_result(result, title="Second")

        try:
            assert first_path is not None and second_path is not None
            assert first_path != second_path
            assert os.path.getsize(first_path) > 0
            assert first_path.endswith(".png")
        finally:
            for path in (first_path, second_path):
                if path and os.path.exists(path):
                    os.remove(path)

    def test_returns_none_without_chartable_table(self) -> None:
        assert build_chart_from_result({"query_results": []}) is None


class TestExtractChartTitle:
    def test_uses_first_meaningful_line(self) -> None:
        result = {"text": "\n**Executive Summary**\nRevenue grew 12% in Q2\n"}
        assert extract_chart_title(result) == "Revenue grew 12% in Q2"

    def test_skips_style_prompt_headings(self) -> None:
        result = {"text": "Key Metrics\nTop region is EMEA"}
        assert extract_chart_title(result) == "Top region is EMEA"

    def test_truncates_long_titles(self) -> None:
        result = {"text": "x" * 200}
        title = extract_chart_title(result)
        assert title is not None and len(title) == 80

    def test_returns_none_for_empty_text(self) -> None:
        assert extract_chart_title({"text": ""}) is None
