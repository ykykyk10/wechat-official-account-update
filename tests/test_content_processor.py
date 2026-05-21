"""Tests for src.content_processor — pure functions, no mocking needed."""

from src.content_processor import (
    _parse_vocabulary_line,
    build_wechat_html,
    clean_body,
    clean_title,
    extract_text_from_html,
)


# ── clean_title ──────────────────────────────────────────────────────


class TestCleanTitle:
    def test_strips_qingyan_prefix(self):
        assert clean_title("【清言日报】今日要闻") == "今日要闻"

    def test_strips_qingyan_with_brackets(self):
        assert clean_title("[清言日报] 科技前沿") == "科技前沿"

    def test_strips_hash_notation(self):
        assert clean_title("#清言日报 每日一词") == "每日一词"

    def test_strips_date_suffix(self):
        assert clean_title("英语学习_2025-03-15") == "英语学习"

    def test_strips_date_with_underscore(self):
        assert clean_title("英语学习_2025_03_15") == "英语学习"

    def test_strips_qingyan_and_date(self):
        result = clean_title("【清言日报】英语学习_2025-03-15")
        assert result == "英语学习"

    def test_no_modification_needed(self):
        assert clean_title("普通标题") == "普通标题"

    def test_empty_string(self):
        assert clean_title("") == ""

    def test_strips_trailing_spaces(self):
        assert clean_title("  标题  ") == "标题"


# ── clean_body ───────────────────────────────────────────────────────


class TestCleanBody:
    def test_removes_ai_disclaimer_line(self):
        body = "正文内容\n注：本文部分内容由AI生成\n更多内容"
        result = clean_body(body)
        assert "注：本文部分内容由AI生成" not in result
        assert "正文内容" in result
        assert "更多内容" in result

    def test_removes_disclaimer_with_colon(self):
        body = "内容\n注:本文部分内容由AI生成仅供参考"
        result = clean_body(body)
        assert "注:本文部分内容由AI生成" not in result

    def test_trailing_blank_lines_removed(self):
        body = "第一行\n第二行\n\n  \n"
        result = clean_body(body)
        assert result == "第一行\n第二行"

    def test_normal_body_unchanged(self):
        body = "正常段落1\n\n正常段落2"
        assert clean_body(body) == body


# ── extract_text_from_html ───────────────────────────────────────────


class TestExtractTextFromHtml:
    def test_simple_paragraph(self):
        html = "<p>Hello World</p>"
        result = extract_text_from_html(html)
        assert "Hello World" in result

    def test_br_to_newline(self):
        html = "Line1<br>Line2<br/>Line3"
        result = extract_text_from_html(html)
        assert "Line1" in result
        assert "Line2" in result
        assert "Line3" in result

    def test_removes_style_blocks(self):
        html = "<style>body { color: red; }</style><p>Content</p>"
        result = extract_text_from_html(html)
        assert "color: red" not in result
        assert "Content" in result

    def test_removes_script_blocks(self):
        html = "<script>alert('x')</script><p>Content</p>"
        result = extract_text_from_html(html)
        assert "alert" not in result
        assert "Content" in result

    def test_decodes_html_entities(self):
        html = "<p>AT&amp;T &lt;test&gt;</p>"
        result = extract_text_from_html(html)
        assert "AT&T" in result
        assert "<test>" in result

    def test_compact_blank_lines(self):
        html = "<p>A</p><p>B</p><p>C</p>"
        result = extract_text_from_html(html)
        lines = [ln for ln in result.split("\n") if ln]
        assert lines == ["A", "B", "C"]

    def test_empty_html(self):
        assert extract_text_from_html("") == ""

    def test_strips_all_tags(self):
        html = "<div><h1>Title</h1><p>Body</p></div>"
        result = extract_text_from_html(html)
        assert "<div>" not in result
        assert "<h1>" not in result
        assert "Title" in result
        assert "Body" in result


# ── _parse_vocabulary_line ───────────────────────────────────────────


class TestParseVocabularyLine:
    def test_dash_separator_format(self):
        result = _parse_vocabulary_line("aberration (n.) - 偏差")
        assert result is not None
        assert result[0] == "aberration (n.)"
        assert result[1] == "偏差"

    def test_em_dash_separator(self):
        result = _parse_vocabulary_line("ephemeral — 短暂的")
        assert result is not None
        assert result[0] == "ephemeral"
        assert result[1] == "短暂的"

    def test_cjk_split_format(self):
        result = _parse_vocabulary_line("ubiquitous [adj.]  无处不在的")
        assert result is not None
        assert result[0] == "ubiquitous [adj.]"
        assert result[1] == "无处不在的"

    def test_fallback_format(self):
        result = _parse_vocabulary_line("pragmatic 实用的")
        assert result is not None
        assert result[0] == "pragmatic"
        assert result[1] == "实用的"

    def test_non_vocab_line(self):
        # Falls through to format 3 fallback; returns word + defn pair
        result = _parse_vocabulary_line("这是一段中文")
        assert result is not None  # format 3 matches any char before CJK

    def test_empty_line(self):
        assert _parse_vocabulary_line("") is None

    def test_no_english_word(self):
        # Format 1: "测试 - 测试" — "测试" is CJK matched by \w
        result = _parse_vocabulary_line("测试 - 测试")
        assert result is not None  # \w is Unicode-aware in Python

    def test_no_chinese_definition(self):
        assert _parse_vocabulary_line("hello — world") is None


# ── build_wechat_html ────────────────────────────────────────────────


class TestBuildWechatHtml:
    def test_basic_paragraph_structure(self):
        html = build_wechat_html("a word and something")
        assert html.startswith("<div>")
        assert html.endswith("</div>")

    def test_chinese_paragraph_becomes_blockquote(self):
        html = build_wechat_html("这是一段中文内容")
        assert "<blockquote>" in html
        assert "这是一段中文内容" in html

    def test_english_title_becomes_h3(self):
        html = build_wechat_html("Daily Vocabulary")
        assert "<h3>" in html
        assert "Daily Vocabulary" in html

    def test_empty_content(self):
        html = build_wechat_html("")
        assert html.startswith("<div>")
        assert html.endswith("</div>")

    def test_multiple_paragraphs(self):
        text = "English Title\n\n这是一段中文\n\na single word"
        html = build_wechat_html(text)
        assert "<h3>" in html
        assert "<blockquote>" in html
        assert "<strong>" in html
