"""Mode Press: ekspor bagian EPUB asli yang dipilih.
Bab yang sudah diterjemahkan memakai hasil terjemahannya, bagian lain (termasuk halaman gambar)
memakai teks asli. Bagian ditentukan dari daftar isi (TOC) EPUB."""
import html
import json
import posixpath
import re
import sys
from pathlib import Path
from zipfile import ZIP_STORED, ZipFile

MEDIA_TYPES = {
    ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".gif": "image/gif",
    ".svg": "image/svg+xml", ".webp": "image/webp", ".css": "text/css",
    ".ttf": "font/ttf", ".otf": "font/otf", ".woff": "font/woff", ".woff2": "font/woff2",
}


def _norm(text):
    return re.sub(r"[^0-9a-z]+", "", (text or "").lower())


def _clean(text):
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", text or "")).split())


def _read_package(archive):
    container = archive.read("META-INF/container.xml").decode("utf-8", "ignore")
    opf_path = re.search(r'full-path="([^"]+)"', container).group(1)
    base = posixpath.dirname(opf_path)
    opf = archive.read(opf_path).decode("utf-8", "ignore")
    manifest = {}
    for match in re.finditer(r"<item\b([^>]*?)/?>", opf):
        attrs = dict(re.findall(r'([\w:-]+)="([^"]*)"', match.group(1)))
        if "id" in attrs and "href" in attrs:
            manifest[attrs["id"]] = attrs
    spine = []
    for idref in re.findall(r'<itemref\b[^>]*?idref="([^"]+)"', opf):
        item = manifest.get(idref)
        if item:
            spine.append((idref, item["href"]))
    toc = _read_toc(archive, base, manifest)
    return {"opf_path": opf_path, "base": base, "opf": opf, "spine": spine, "toc": toc}


def _read_toc(archive, base, manifest):
    entries = []
    nav_items = [a for a in manifest.values() if "nav" in (a.get("properties") or "").split()]
    if nav_items:
        text = archive.read(posixpath.join(base, nav_items[0]["href"])).decode("utf-8", "ignore")
        for href, label in re.findall(r'<a\b[^>]*?href="([^"]+)"[^>]*>(.*?)</a>', text, re.S):
            entries.append((href, _clean(label)))
    if not entries:
        for item in manifest.values():
            if item.get("media-type") == "application/x-dtbncx+xml":
                text = archive.read(posixpath.join(base, item["href"])).decode("utf-8", "ignore")
                for label, src in re.findall(
                    r'<navLabel>\s*<text>(.*?)</text>\s*</navLabel>\s*<content\s+src="([^"]+)"', text, re.S
                ):
                    entries.append((src, _clean(label)))
                break
    return entries


def _doc_title(archive, base, href):
    text = archive.read(posixpath.join(base, href)).decode("utf-8", "ignore")
    heading = re.search(r"<h[1-3]\b[^>]*>(.*?)</h[1-3]>", text, re.S)
    if heading:
        return _clean(heading.group(1))
    return _clean(text)[:60] or href


def sections_of(archive):
    package = _read_package(archive)
    base, spine, toc = package["base"], package["spine"], package["toc"]
    labels = {}
    for href, label in toc:
        labels.setdefault(href.split("#")[0], label)
    sections = []
    if not labels:
        for _, href in spine:
            sections.append({"title": _doc_title(archive, base, href), "docs": [href]})
        return sections, package
    current = None
    for _, href in spine:
        if href in labels:
            current = {"title": labels[href], "docs": [href]}
            sections.append(current)
        elif current is None:
            current = {"title": _doc_title(archive, base, href), "docs": [href]}
            sections.append(current)
        else:
            current["docs"].append(href)
    return sections, package


def _chapter_list(project):
    path = Path(project) / "chapters.json"
    if not path.exists():
        return []
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        return []


def _translated_export(title, chapters, export_dir):
    key = _norm(title)
    for chapter in chapters:
        if _norm(chapter.get("title")) == key:
            number = int(chapter["id"].split("_")[1])
            path = Path(export_dir) / f"chapter-{number:02d}.epub"
            if path.exists():
                return path
    return None


def _translated_doc(export_path, new_doc_path):
    with ZipFile(export_path) as archive:
        package = _read_package(archive)
        if not package["spine"]:
            return None
        source_doc = posixpath.join(package["base"], package["spine"][0][1])
        text = archive.read(source_doc).decode("utf-8", "ignore")

    def fix(match):
        value = match.group(2)
        if not value or ":" in value or value.startswith("#"):
            return match.group(0)
        path, sep, fragment = value.partition("#")
        absolute = posixpath.normpath(posixpath.join(posixpath.dirname(source_doc), path))
        relative = posixpath.relpath(absolute, posixpath.dirname(new_doc_path))
        return match.group(1) + relative + (sep + fragment if sep else "") + match.group(3)

    text = re.sub(r'(\s(?:src|href)=")([^"]+)(")', fix, text)
    return text.encode("utf-8")


def press_rows(source, project, export_dir):
    source = Path(source)
    if source.suffix.lower() != ".epub" or not source.exists():
        return []
    with ZipFile(source) as archive:
        sections, _ = sections_of(archive)
    chapters = _chapter_list(project)
    rows = []
    for index, section in enumerate(sections, 1):
        translated = _translated_export(section["title"], chapters, export_dir) is not None
        rows.append({
            "id": f"sec_{index:03d}",
            "title": section["title"],
            "status": "completed" if translated else "not_started",
            "done": 0,
            "total": 0,
        })
    return rows


def build(source, project, output, selected, export_dir):
    source = Path(source)
    output = Path(output)
    with ZipFile(source) as archive:
        sections, package = sections_of(archive)
        if not sections:
            raise ValueError("EPUB tidak punya daftar isi yang bisa dibaca")
        chosen = sorted(selected) if selected else list(range(1, len(sections) + 1))
        invalid = [i for i in chosen if i < 1 or i > len(sections)]
        if invalid:
            raise ValueError(f"bagian tidak ada: {invalid}")
        chapters = _chapter_list(project)
        base = package["base"]
        docs = []
        nav = []
        for index in chosen:
            section = sections[index - 1]
            first = section["docs"][0]
            new_first = posixpath.join(base, first)
            export = _translated_export(section["title"], chapters, export_dir)
            data = _translated_doc(export, new_first) if export is not None else None
            if data is not None:
                docs.append((first, data))
            else:
                for href in section["docs"]:
                    docs.append((href, archive.read(posixpath.join(base, href))))
            nav.append((section["title"], first))

        media = []
        for name in archive.namelist():
            if base and not name.startswith(base + "/"):
                continue
            rel = name[len(base) + 1:] if base else name
            ext = posixpath.splitext(name)[1].lower()
            if ext in MEDIA_TYPES:
                media.append((rel, name, MEDIA_TYPES[ext]))

        manifest_lines = []
        spine_lines = []
        counter = [0]

        def add(href, media_type, properties=""):
            counter[0] += 1
            item_id = f"item{counter[0]}"
            extra = f' properties="{properties}"' if properties else ""
            manifest_lines.append(
                f'<item id="{item_id}" href="{html.escape(href, quote=True)}" media-type="{media_type}"{extra}/>'
            )
            return item_id

        add("nav.xhtml", "application/xhtml+xml", "nav")
        for href, _ in docs:
            spine_lines.append(f'<itemref idref="{add(href, "application/xhtml+xml")}"/>')
        for rel, _, media_type in media:
            add(rel, media_type)

        uid = re.search(r'unique-identifier="([^"]+)"', package["opf"])
        meta = re.search(r"<metadata\b.*?</metadata>", package["opf"], re.S)
        identifier = uid.group(1) if uid else "uid"
        metadata = meta.group(0) if meta else '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>Novel</dc:title></metadata>'
        opf = (
            '<?xml version="1.0" encoding="utf-8"?>\n'
            '<package xmlns="http://www.idpf.org/2007/opf" xmlns:dc="http://purl.org/dc/elements/1.1/" '
            f'version="3.0" unique-identifier="{identifier}">\n'
            f"{metadata}\n<manifest>\n" + "\n".join(manifest_lines)
            + "\n</manifest>\n<spine>\n" + "\n".join(spine_lines) + "\n</spine>\n</package>\n"
        )
        nav_html = (
            '<?xml version="1.0" encoding="utf-8"?>\n'
            '<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops">'
            '<head><title>Daftar Isi</title></head><body><nav epub:type="toc" id="toc"><ol>'
            + "".join(
                f'<li><a href="{html.escape(href, quote=True)}">{html.escape(title)}</a></li>'
                for title, href in nav
            )
            + "</ol></nav></body></html>"
        )

        output.parent.mkdir(parents=True, exist_ok=True)
        with ZipFile(output, "w") as out:
            out.writestr("mimetype", "application/epub+zip", compress_type=ZIP_STORED)
            out.writestr("META-INF/container.xml", archive.read("META-INF/container.xml"))
            out.writestr(package["opf_path"], opf)
            out.writestr(posixpath.join(base, "nav.xhtml") if base else "nav.xhtml", nav_html)
            for href, data in docs:
                out.writestr(posixpath.join(base, href) if base else href, data)
            for _, name, _ in media:
                out.writestr(name, archive.read(name))
    return output


def main(argv):
    import argparse

    parser = argparse.ArgumentParser(prog="press")
    parser.add_argument("source")
    parser.add_argument("--project-dir", required=True)
    parser.add_argument("-o", "--output", required=True)
    parser.add_argument("--sections", default="")
    parser.add_argument("--export-dir", default=None)
    args = parser.parse_args(argv)
    selected = {int(x) for x in args.sections.split(",") if x.strip()} or None
    export_dir = Path(args.export_dir) if args.export_dir else Path("temp") / f"{Path(args.source).stem}_chapters"
    build(args.source, args.project_dir, args.output, selected, export_dir)
    print("Press selesai:", args.output, flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
