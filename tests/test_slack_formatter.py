"""Unit tests for server/slack_formatter.py: mrkdwn conversion and Block Kit."""

from server.slack_formatter import (
    MAX_BLOCKS_PER_MESSAGE,
    MAX_SECTION_TEXT_LENGTH,
    _chunk_text,
    extract_suggested_questions,
    format_follow_up_questions,
    format_genie_for_slack,
    to_slack_mrkdwn,
)


class TestToSlackMrkdwn:
    def test_converts_bold_markdown(self) -> None:
        assert to_slack_mrkdwn("**Revenue** grew") == "*Revenue* grew"

    def test_converts_headings_to_bold_lines(self) -> None:
        assert to_slack_mrkdwn("# Title") == "*Title*"
        assert to_slack_mrkdwn("## Subtitle") == "*Subtitle*"
        assert to_slack_mrkdwn("### Section") == "*Section*"

    def test_empty_input_returns_empty_string(self) -> None:
        assert to_slack_mrkdwn("") == ""

    def test_strips_surrounding_whitespace(self) -> None:
        assert to_slack_mrkdwn("  plain text \n") == "plain text"


class TestChunkText:
    def test_short_text_is_one_chunk(self) -> None:
        assert _chunk_text("short answer") == ["short answer"]

    def test_empty_text_yields_no_chunks(self) -> None:
        assert _chunk_text("") == []

    def test_long_text_splits_within_limit(self) -> None:
        lines = "\n".join(f"line {index}" for index in range(1000))
        chunks = _chunk_text(lines)
        assert len(chunks) > 1
        assert all(len(chunk) <= MAX_SECTION_TEXT_LENGTH for chunk in chunks)

    def test_chunks_preserve_all_content(self) -> None:
        lines = "\n".join(f"line {index}" for index in range(1000))
        chunks = _chunk_text(lines)
        rejoined = "\n".join(chunks)
        assert "line 0" in rejoined and "line 999" in rejoined


class TestExtractSuggestedQuestions:
    def test_collects_questions_from_attachments(self) -> None:
        result = {
            "attachments": [
                {"suggested_questions": {"questions": ["What about Q2?", "Top region?"]}},
                {"text": {"content": "no suggestions here"}},
            ]
        }
        assert extract_suggested_questions(result) == ["What about Q2?", "Top region?"]

    def test_no_attachments_yields_empty_list(self) -> None:
        assert extract_suggested_questions({"attachments": []}) == []


class TestFormatFollowUpQuestions:
    def test_formats_as_bullets_capped_at_three(self) -> None:
        formatted = format_follow_up_questions(["a", "b", "c", "d"])
        assert formatted.startswith("*Suggested follow-up questions:*")
        assert formatted.count("•") == 3

    def test_empty_list_yields_empty_string(self) -> None:
        assert format_follow_up_questions([]) == ""


class TestFormatGenieForSlack:
    def test_builds_header_plus_sections(self) -> None:
        blocks = format_genie_for_slack({"text": "**Answer**: revenue grew"})

        assert blocks[0]["type"] == "header"
        assert blocks[1]["type"] == "section"
        assert blocks[1]["text"]["text"] == "*Answer*: revenue grew"

    def test_respects_block_limit_for_huge_answers(self) -> None:
        huge_text = "\n".join(f"paragraph {index} " + "x" * 100 for index in range(5000))
        blocks = format_genie_for_slack({"text": huge_text})
        assert len(blocks) <= MAX_BLOCKS_PER_MESSAGE
