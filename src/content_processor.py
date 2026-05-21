"""
Content processing: title/body cleaning, vocabulary parsing, HTML construction.
Extracted from the original wechat_qingyan_publish.py for reuse across modules.
"""

import html as html_mod
import re

# ── Title cleaning ──────────────────────────────────────────────────


def clean_title(raw_subject: str) -> str:
    """Clean article title: strip 【清言日报】 prefix and date suffix."""
    title = re.sub(r"[【\[]\s*清言日报\s*[】\]]\s*", "", raw_subject)
    title = re.sub(r"#\s*清言日报\s*", "", title)
    title = re.sub(r"[_＿]?\d{4}[-_]\d{2}[-_]\d{2}\s*$", "", title)
    return title.strip()


# ── Body cleaning ───────────────────────────────────────────────────


def clean_body(content_text: str) -> str:
    """Clean body text: remove AI disclaimer lines and trailing blanks."""
    lines = content_text.split("\n")
    cleaned: list[str] = []
    for line in lines:
        if re.match(r"^\s*注\s*[:：]\s*本文", line):
            continue
        if "注:本文部分内容由AI生成" in line:
            continue
        cleaned.append(line)
    while cleaned and not cleaned[-1].strip():
        cleaned.pop()
    return "\n".join(cleaned)


# ── HTML body extraction from raw email ─────────────────────────────


def extract_text_from_html(html_content: str) -> str:
    """Extract plain text from HTML, preserving basic layout."""
    text = html_content
    # Remove style and script blocks
    text = re.sub(r"<style[^>]*>.*?</style>", "", text, flags=re.DOTALL)
    text = re.sub(r"<script[^>]*>.*?</script>", "", text, flags=re.DOTALL)
    # Replace block-level tags with newlines
    text = re.sub(r"<br\s*/?>", "\n", text)
    text = re.sub(r"</p>", "\n\n", text)
    text = re.sub(r"</div>", "\n", text)
    text = re.sub(r"</tr>", "\n", text)
    text = re.sub(r"</td>", "\t", text)
    # Strip remaining tags
    text = re.sub(r"<[^>]+>", "", text)
    # Decode HTML entities
    for entity, char in [
        ("&nbsp;", " "),
        ("&amp;", "&"),
        ("&lt;", "<"),
        ("&gt;", ">"),
        ("&quot;", '"'),
    ]:
        text = text.replace(entity, char)
    # Compact blank lines
    lines = text.split("\n")
    cleaned: list[str] = []
    for line in lines:
        stripped = line.strip()
        if stripped:
            cleaned.append(stripped)
        elif cleaned and cleaned[-1] != "":
            cleaned.append("")
    return "\n".join(cleaned)


# ── Vocabulary parsing ──────────────────────────────────────────────


def _parse_vocabulary_line(line: str) -> tuple[str, str] | None:
    """Parse a vocabulary entry line.

    Supports three formats:
      Format 1: Word (n.) - 释义           (dash separator)
      Format 2: Word [adj.] 释义           (CJK split, brackets for POS)
      Format 3: Word 释义                  (fallback: first CJK char)
    """
    stripped = line.strip()

    # Format 1: dash separator
    m = re.match(r"^(.+?)\s*[-–—]\s*(.+)$", stripped)
    if m:
        word = m.group(1).strip()
        defn = m.group(2).strip()
        if re.search(r"\w", word) and re.search(r"[\u4e00-\u9fff]", defn):
            return (word, defn)

    # Format 2: CJK split with multi-space before CJK
    m2 = re.match(
        r"^([\w\s\[\]\(\)\.,;:/]+?)\s{2,}([\u4e00-\u9fff].+)$", stripped
    )
    if m2:
        word = m2.group(1).strip()
        defn = m2.group(2).strip()
        if re.search(r"\w", word) and re.search(r"[\u4e00-\u9fff]", defn):
            return (word, defn)

    # Format 3: fallback — first CJK character is the split
    m3 = re.match(
        r"^([\w\s\[\]\(\)\.,;:/]+?)([\u4e00-\u9fff][\u4e00-\u9fff\s，,、；;。．·]+)$",
        stripped,
    )
    if m3:
        word = m3.group(1).strip()
        defn = m3.group(2).strip()
        if re.search(r"\w", word):
            return (word, defn)

    return None


# ── HTML builder ────────────────────────────────────────────────────


def build_wechat_html(content_text: str) -> str:
    """Convert cleaned plain text to WeChat-editor-friendly HTML."""
    lines = content_text.split("\n")
    html_parts: list[str] = ['<div>']
    in_table = False
    vocab_rows: list[tuple[str, str]] = []
    table_labels = {"📝", "核心雅思词汇", "词汇总结表", "词汇表"}

    is_english_title = re.compile(r"^[A-Z][a-zA-Z\s\-—,]+[a-zA-Z)]$")
    starts_with_chinese = re.compile(r"^[\u4e00-\u9fff]")

    def flush_table() -> None:
        nonlocal vocab_rows, in_table
        if not vocab_rows:
            return
        html_parts.append("<p><strong>📝 词汇 | 释义</strong></p>")
        for word, defn in vocab_rows:
            html_parts.append(
                f"<p><strong>{html_mod.escape(word)}</strong> — {html_mod.escape(defn)}</p>"
            )
        vocab_rows = []
        in_table = False

    for line in lines:
        stripped = line.strip()
        if not stripped:
            flush_table()
            continue

        # Check for vocabulary table marker
        is_table_marker = any(label in stripped for label in table_labels)
        if is_table_marker:
            flush_table()
            in_table = True
            continue

        # Try to parse as vocabulary entry if in table
        if in_table:
            parsed = _parse_vocabulary_line(stripped)
            if parsed:
                vocab_rows.append(parsed)
                continue
            else:
                flush_table()

        # Normal paragraph processing
        escaped = html_mod.escape(stripped)
        if is_english_title.match(stripped) and len(stripped) < 60:
            html_parts.append(f"<h3>{escaped}</h3>")
        elif starts_with_chinese.match(stripped):
            html_parts.append(f"<blockquote>{escaped}</blockquote>")
        elif re.search(r"\w", stripped):
            html_parts.append(f"<p><strong>{escaped}</strong></p>")
        else:
            html_parts.append(f"<p>{escaped}</p>")

    flush_table()
    html_parts.append("</div>")
    return "\n".join(html_parts)
