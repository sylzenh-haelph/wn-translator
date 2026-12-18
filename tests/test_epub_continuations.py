from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from models.document import Document, Paragraph, TextRun
from translation.chapter_splitter import DocumentChapterSplitter


def body(prefix, n):
    return [
        Paragraph(id=f"{prefix}{i}", runs=[TextRun(f"Kalimat {prefix}{i} cerita.")], style={})
        for i in range(n)
    ]


def test_continuation_file_joins_previous_chapter():
    a = [Paragraph(id="ha", runs=[TextRun("Chapter 1: X")], style={"heading_level": 1})] + body("a", 9)
    b = [Paragraph(id="hb", runs=[TextRun("Chapter 1: X")], style={})] + body("b", 9)
    c = [Paragraph(id="hc", runs=[TextRun("Chapter 2: Y")], style={"heading_level": 1})] + body("c", 9)
    spine_map = {}
    for group, idref in ((a, "sa"), (b, "sb"), (c, "sc")):
        for paragraph in group:
            spine_map[paragraph.id] = idref
    document = Document(
        title="Novel",
        paragraphs=a + b + c,
        metadata={"epub": {
            "spine": ["sa", "sb", "sc"],
            "paragraph_spine_map": spine_map,
            "navigation_items": {},
        }},
    )
    chapters = DocumentChapterSplitter().split(document)
    assert [chapter.title for chapter in chapters] == ["Chapter 1: X", "Chapter 2: Y"]
    ids = [paragraph.id for paragraph in chapters[0].paragraphs]
    assert "b0" in ids and "b8" in ids
    assert "hb" not in ids
