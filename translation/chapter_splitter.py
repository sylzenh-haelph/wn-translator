import re
from dataclasses import dataclass, field

from models.document import Document, Paragraph
from translation.epub_spine_classifier import (
    classify_spine_document,
)

CHAPTER_TITLE_RE = re.compile(r"^(Chapter|Extra Chapter)\b", re.I)


def _norm_title(text):
    return re.sub(r"[^0-9a-z]+", "", (text or "").lower())


def _is_continuation(marker_title, previous_title):
    # Tanpa penanda bab: lanjutan. Dengan penanda: lanjutan kalau diawali judul bab sebelumnya (judul berulang).
    if not previous_title:
        return False
    if not marker_title:
        return True
    return _norm_title(marker_title).startswith(_norm_title(previous_title))


@dataclass
class DocumentChapter:
    chapter_id: str
    title: str
    paragraphs: list[Paragraph] = field(default_factory=list)
    heading: Paragraph | None = None
    translated_title: str | None = None

    @property
    def display_title(self) -> str:
        return self.translated_title or self.title


class DocumentChapterSplitter:
    """
    Split a parsed document into chapters.

    For EPUB documents, the EPUB spine is the authoritative
    chapter boundary. Headings inside a spine document are
    content unless they are the first heading representing
    the chapter title.

    Table-of-contents documents are excluded from chapter
    processing.

    For non-EPUB documents, fall back to heading-based splitting.
    """

    TOC_TITLES = {
        "contents",
        "table of contents",
        "toc",
        "daftar isi",
        "isi",
        "daftar kandungan",
    }

    def __init__(self, ai_classifier=None):
        self.ai_classifier = ai_classifier

    def split(
        self,
        document: Document,
    ) -> list[DocumentChapter]:
        epub_structure = document.metadata.get("epub")

        if (
            epub_structure
            and epub_structure.get("spine")
        ):
            return self._split_epub(
                document,
                epub_structure,
            )

        return self._split_heading_based(document)

    @classmethod
    def _is_toc_document(
        cls,
        title: str,
        idref: str = "",
    ) -> bool:
        normalized_title = " ".join(
            title.strip().lower().split()
        )

        if normalized_title in cls.TOC_TITLES:
            return True

        normalized_idref = idref.strip().lower()

        toc_markers = (
            "toc",
            "contents",
            "tableofcontents",
            "daftarisi",
        )

        return any(
            marker in normalized_idref
            for marker in toc_markers
        )

    def _split_epub(
        self,
        document: Document,
        structure: dict,
    ) -> list[DocumentChapter]:
        spine = structure.get("spine", [])

        paragraph_spine_map = structure.get(
            "paragraph_spine_map",
            {},
        )

        if not paragraph_spine_map:
            return self._split_heading_based(
                document
            )

        paragraphs_by_spine: dict[
            str,
            list[Paragraph],
        ] = {
            idref: []
            for idref in spine
        }

        for paragraph in document.paragraphs:
            idref = paragraph_spine_map.get(
                paragraph.id
            )

            if idref in paragraphs_by_spine:
                paragraphs_by_spine[idref].append(
                    paragraph
                )

        chapters: list[DocumentChapter] = []

        navigation_items = structure.get(
            "navigation_items",
            {},
        )

        for idref in spine:
            if idref in navigation_items:
                continue

            source_paragraphs = (
                paragraphs_by_spine.get(
                    idref,
                    [],
                )
            )

            if not source_paragraphs:
                continue

            heading = None
            title = ""

            # Classify each EPUB spine document. Deterministic
            # classification is authoritative when evidence is strong.
            classification = classify_spine_document(
                source_paragraphs
            )

            if (
                classification.classification == "ambiguous"
                and self.ai_classifier is not None
            ):
                classification = self.ai_classifier(
                    source_paragraphs,
                    idref,
                    document,
                )

            # Front/title-matter spine documents are not
            # translation chapters.
            if classification.classification == "front_matter":
                continue

            # The first heading in the spine
            # document is treated as its title.
            for paragraph in source_paragraphs:
                if (
                    paragraph.style.get(
                        "heading_level"
                    )
                    is not None
                ):
                    heading = paragraph
                    title = paragraph.text.strip()
                    break

            # Judul bab sering berupa paragraf biasa, bukan heading.
            # Heading tetap di isi agar chunk yang sudah ada tidak berubah.
            if not title:
                for paragraph in source_paragraphs:
                    text = paragraph.text.strip()
                    if CHAPTER_TITLE_RE.match(text):
                        title = text
                        break

            # File lanjutan (tanpa heading) milik bab sebelumnya: judul berulang di atasnya
            # atau tanpa penanda bab. Dulu jadi bab terpisah dengan judul dari isi.
            if heading is None and chapters and _is_continuation(title, chapters[-1].title):
                previous = chapters[-1]
                previous_key = _norm_title(previous.title)
                for paragraph in source_paragraphs:
                    if previous_key and _norm_title(paragraph.text) == previous_key:
                        continue
                    previous.paragraphs.append(paragraph)
                continue

            if not title:
                # Bagian tanpa judul (mis. diary tanpa heading) diberi nama dari kalimat pertamanya,
                # bukan judul novel, supaya tidak dianggap sampul dan ikut tersembunyi di UI.
                first = next((p.text.strip() for p in source_paragraphs if p.text.strip()), "")
                if len(first) > 60:
                    title = first[:60].rstrip() + "…"
                else:
                    title = first or document.title or "Untitled Chapter"

            # Exclude standalone TOC documents.
            if self._is_toc_document(
                title=title,
                idref=idref,
            ):
                continue

            chapter_paragraphs = [
                paragraph
                for paragraph in source_paragraphs
                if paragraph.id
                != (
                    heading.id
                    if heading
                    else None
                )
            ]

            chapter_number = len(chapters) + 1

            chapters.append(
                DocumentChapter(
                    chapter_id=(
                        f"chapter_{chapter_number:03d}"
                    ),
                    title=title,
                    paragraphs=chapter_paragraphs,
                    heading=heading,
                )
            )

        return chapters

    def _split_heading_based(
        self,
        document: Document,
    ) -> list[DocumentChapter]:
        chapters: list[DocumentChapter] = []

        current_paragraphs: list[Paragraph] = []
        current_title = ""
        current_heading: Paragraph | None = None

        chapter_number = 1

        for paragraph in document.paragraphs:
            heading_level = paragraph.style.get(
                "heading_level"
            )

            is_heading = heading_level is not None

            if is_heading:
                if current_paragraphs:
                    chapters.append(
                        DocumentChapter(
                            chapter_id=(
                                f"chapter_"
                                f"{chapter_number:03d}"
                            ),
                            title=current_title or document.title,
                            paragraphs=current_paragraphs,
                            heading=current_heading,
                        )
                    )

                    chapter_number += 1

                current_paragraphs = []
                current_title = paragraph.text.strip()
                current_heading = paragraph
                continue

            current_paragraphs.append(paragraph)

        if current_paragraphs:
            chapters.append(
                DocumentChapter(
                    chapter_id=(
                        f"chapter_"
                        f"{chapter_number:03d}"
                    ),
                    title=current_title or document.title,
                    paragraphs=current_paragraphs,
                    heading=current_heading,
                )
            )

        if (
            not chapters
            and document.paragraphs
        ):
            chapters.append(
                DocumentChapter(
                    chapter_id="chapter_001",
                    title=document.title,
                    paragraphs=list(
                        document.paragraphs
                    ),
                    heading=None,
                )
            )

        return chapters
