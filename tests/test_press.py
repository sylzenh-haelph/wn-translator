from pathlib import Path
import sys
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import press


def make_epub(path):
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("mimetype", "application/epub+zip", compress_type=zipfile.ZIP_STORED)
        z.writestr("META-INF/container.xml",
                   '<?xml version="1.0"?><container version="1.0" '
                   'xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles>'
                   '<rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/>'
                   '</rootfiles></container>')
        z.writestr("OEBPS/content.opf",
                   '<?xml version="1.0"?><package xmlns="http://www.idpf.org/2007/opf" version="3.0" '
                   'unique-identifier="bookid"><metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
                   '<dc:title>Novel</dc:title><dc:identifier id="bookid">x</dc:identifier></metadata>'
                   '<manifest><item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>'
                   '<item id="a" href="Text/a.xhtml" media-type="application/xhtml+xml"/>'
                   '<item id="b" href="Text/b.xhtml" media-type="application/xhtml+xml"/></manifest>'
                   '<spine><itemref idref="a"/><itemref idref="b"/></spine></package>')
        z.writestr("OEBPS/nav.xhtml",
                   '<html xmlns="http://www.w3.org/1999/xhtml"><body><nav epub:type="toc" '
                   'xmlns:epub="http://www.idpf.org/2007/ops"><ol>'
                   '<li><a href="Text/a.xhtml">Bab A</a></li><li><a href="Text/b.xhtml">Bab B</a></li>'
                   '</ol></nav></body></html>')
        z.writestr("OEBPS/Text/a.xhtml",
                   '<html xmlns="http://www.w3.org/1999/xhtml"><body><h1>Bab A</h1><p>isi a</p></body></html>')
        z.writestr("OEBPS/Text/b.xhtml",
                   '<html xmlns="http://www.w3.org/1999/xhtml"><body><h1>Bab B</h1><p>isi b</p></body></html>')


def test_press_keeps_only_selected_sections(tmp_path):
    source = tmp_path / "novel.epub"
    make_epub(source)
    out = tmp_path / "out.epub"
    press.build(source, tmp_path / "proj", out, {2}, tmp_path / "exports")
    with zipfile.ZipFile(out) as z:
        names = z.namelist()
        opf = z.read("OEBPS/content.opf").decode("utf-8")
        nav = z.read("OEBPS/nav.xhtml").decode("utf-8")
    assert "OEBPS/Text/b.xhtml" in names
    assert "OEBPS/Text/a.xhtml" not in names
    assert opf.count("<itemref") == 1
    assert "Bab B" in nav
    assert "Bab A" not in nav
