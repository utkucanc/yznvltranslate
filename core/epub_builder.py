"""Yalnızca Python standart kütüphanesiyle çalışan EPUB 3 yazıcısı."""

from __future__ import annotations

import datetime
import html
import os
import re
import tempfile
import uuid
import zipfile

_INVALID_XML_CHARS_RE = re.compile(
    r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]"
)

_DEFAULT_CSS = """body {
    font-family: serif;
    line-height: 1.6;
    margin: 1em;
}
h2 {
    margin-top: 1em;
    margin-bottom: 0.8em;
    line-height: 1.3;
}
p {
    text-indent: 1.5em;
    margin-top: 0;
    margin-bottom: 0.5em;
}
"""


def _clean_and_escape(text: str | None) -> str:
    """XML 1.0 için geçersiz kontrol karakterlerini temizler ve HTML/XML kaçışı uygular."""
    if not text:
        return ""
    cleaned = _INVALID_XML_CHARS_RE.sub("", str(text))
    return html.escape(cleaned, quote=True)


class EpubBuilder:
    """Standart kütüphane tabanlı, geriye dönük NCX destekli EPUB 3 oluşturucu."""

    def __init__(
        self,
        title: str,
        language: str = "tr",
        author: str = "",
        identifier: str | None = None,
    ) -> None:
        self.title = title if title is not None else ""
        self.language = language or "tr"
        self.author = author if author is not None else ""
        self.identifier = identifier if identifier else f"urn:uuid:{uuid.uuid4()}"
        self._chapters: list[tuple[str, list[str]]] = []

    def add_chapter(self, title: str, paragraphs: list[str]) -> None:
        """Kitaba yeni bir bölüm ekler; boş veya yalnızca boşluk içeren paragrafları atlar."""
        clean_paragraphs = [
            p for p in paragraphs if isinstance(p, str) and p.strip()
        ]
        self._chapters.append((title if title is not None else "", clean_paragraphs))

    def write(self, path: str | os.PathLike[str]) -> None:
        """EPUB arşivini geçici bir dosyaya yazar ve atomik olarak hedef yola taşır."""
        target_path = os.fspath(path)
        parent_dir = os.path.dirname(os.path.abspath(target_path))
        if parent_dir:
            os.makedirs(parent_dir, exist_ok=True)

        tmp_fd, tmp_path = tempfile.mkstemp(
            dir=parent_dir or ".",
            prefix=".epub_tmp_",
            suffix=".epub",
        )
        os.close(tmp_fd)

        try:
            with zipfile.ZipFile(tmp_path, "w") as zf:
                # EPUB standardı gereği mimetype ilk girdi ve sıkıştırmasız olmalıdır.
                zf.writestr(
                    "mimetype",
                    b"application/epub+zip",
                    compress_type=zipfile.ZIP_STORED,
                )
                zf.writestr(
                    "META-INF/container.xml",
                    self._build_container_xml().encode("utf-8"),
                    compress_type=zipfile.ZIP_DEFLATED,
                )
                zf.writestr(
                    "OEBPS/style.css",
                    _DEFAULT_CSS.encode("utf-8"),
                    compress_type=zipfile.ZIP_DEFLATED,
                )
                zf.writestr(
                    "OEBPS/content.opf",
                    self._build_content_opf().encode("utf-8"),
                    compress_type=zipfile.ZIP_DEFLATED,
                )
                zf.writestr(
                    "OEBPS/nav.xhtml",
                    self._build_nav_xhtml().encode("utf-8"),
                    compress_type=zipfile.ZIP_DEFLATED,
                )
                zf.writestr(
                    "OEBPS/toc.ncx",
                    self._build_toc_ncx().encode("utf-8"),
                    compress_type=zipfile.ZIP_DEFLATED,
                )
                for idx, (chap_title, paragraphs) in enumerate(self._chapters, start=1):
                    zf.writestr(
                        f"OEBPS/chapter_{idx}.xhtml",
                        self._build_chapter_xhtml(chap_title, paragraphs).encode("utf-8"),
                        compress_type=zipfile.ZIP_DEFLATED,
                    )

            os.replace(tmp_path, target_path)
        except Exception:
            if os.path.exists(tmp_path):
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass
            raise

    def _build_container_xml(self) -> str:
        return (
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">\n'
            "  <rootfiles>\n"
            '    <rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/>\n'
            "  </rootfiles>\n"
            "</container>\n"
        )

    def _build_content_opf(self) -> str:
        esc_id = _clean_and_escape(self.identifier)
        esc_title = _clean_and_escape(self.title)
        esc_lang = _clean_and_escape(self.language)
        esc_author = _clean_and_escape(self.author)
        modified = datetime.datetime.now(datetime.timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%SZ"
        )

        creator_line = (
            f"    <dc:creator>{esc_author}</dc:creator>\n"
            if self.author and self.author.strip()
            else ""
        )

        manifest_items = [
            '    <item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>',
            '    <item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml"/>',
            '    <item id="style" href="style.css" media-type="text/css"/>',
        ]
        spine_items = []
        for idx in range(1, len(self._chapters) + 1):
            manifest_items.append(
                f'    <item id="chapter_{idx}" href="chapter_{idx}.xhtml" media-type="application/xhtml+xml"/>'
            )
            spine_items.append(f'    <itemref idref="chapter_{idx}"/>')
        spine_items.append('    <itemref idref="nav" linear="no"/>')

        manifest_block = "\n".join(manifest_items)
        spine_block = "\n".join(spine_items)

        return (
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="BookId">\n'
            '  <metadata xmlns:dc="http://purl.org/dc/elements/1.1/">\n'
            f'    <dc:identifier id="BookId">{esc_id}</dc:identifier>\n'
            f"    <dc:title>{esc_title}</dc:title>\n"
            f"    <dc:language>{esc_lang}</dc:language>\n"
            f"{creator_line}"
            f'    <meta property="dcterms:modified">{modified}</meta>\n'
            "  </metadata>\n"
            "  <manifest>\n"
            f"{manifest_block}\n"
            "  </manifest>\n"
            '  <spine toc="ncx">\n'
            f"{spine_block}\n"
            "  </spine>\n"
            "</package>\n"
        )

    def _build_nav_xhtml(self) -> str:
        esc_title = _clean_and_escape(self.title)
        esc_lang = _clean_and_escape(self.language)
        nav_items = []
        for idx, (chap_title, _) in enumerate(self._chapters, start=1):
            esc_chap = _clean_and_escape(chap_title)
            nav_items.append(
                f'        <li><a href="chapter_{idx}.xhtml">{esc_chap}</a></li>'
            )
        items_block = "\n".join(nav_items)
        ol_block = f"      <ol>\n{items_block}\n      </ol>" if items_block else "      <ol/>"

        return (
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            "<!DOCTYPE html>\n"
            '<html xmlns="http://www.w3.org/1999/xhtml" '
            'xmlns:epub="http://www.idpf.org/2007/ops" '
            f'lang="{esc_lang}" xml:lang="{esc_lang}">\n'
            "  <head>\n"
            '    <meta charset="utf-8"/>\n'
            f"    <title>{esc_title}</title>\n"
            '    <link rel="stylesheet" type="text/css" href="style.css"/>\n'
            "  </head>\n"
            "  <body>\n"
            '    <nav epub:type="toc" id="toc">\n'
            f"      <h1>{esc_title}</h1>\n"
            f"{ol_block}\n"
            "    </nav>\n"
            "  </body>\n"
            "</html>\n"
        )

    def _build_toc_ncx(self) -> str:
        esc_id = _clean_and_escape(self.identifier)
        esc_title = _clean_and_escape(self.title)
        nav_points = []
        for idx, (chap_title, _) in enumerate(self._chapters, start=1):
            esc_chap = _clean_and_escape(chap_title)
            nav_points.append(
                f'    <navPoint id="navPoint-{idx}" playOrder="{idx}">\n'
                f"      <navLabel>\n"
                f"        <text>{esc_chap}</text>\n"
                f"      </navLabel>\n"
                f'      <content src="chapter_{idx}.xhtml"/>\n'
                f"    </navPoint>"
            )
        nav_map_body = "\n".join(nav_points)
        nav_map = (
            f"  <navMap>\n{nav_map_body}\n  </navMap>"
            if nav_map_body
            else "  <navMap/>"
        )

        return (
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1">\n'
            "  <head>\n"
            f'    <meta name="dtb:uid" content="{esc_id}"/>\n'
            '    <meta name="dtb:depth" content="1"/>\n'
            '    <meta name="dtb:totalPageCount" content="0"/>\n'
            '    <meta name="dtb:maxPageNumber" content="0"/>\n'
            "  </head>\n"
            "  <docTitle>\n"
            f"    <text>{esc_title}</text>\n"
            "  </docTitle>\n"
            f"{nav_map}\n"
            "</ncx>\n"
        )

    def _build_chapter_xhtml(self, title: str, paragraphs: list[str]) -> str:
        esc_title = _clean_and_escape(title)
        esc_lang = _clean_and_escape(self.language)
        p_lines = [f"    <p>{_clean_and_escape(p)}</p>" for p in paragraphs]
        body_paragraphs = "\n".join(p_lines)
        paragraphs_block = f"\n{body_paragraphs}" if body_paragraphs else ""

        return (
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            "<!DOCTYPE html>\n"
            '<html xmlns="http://www.w3.org/1999/xhtml" '
            f'lang="{esc_lang}" xml:lang="{esc_lang}">\n'
            "  <head>\n"
            '    <meta charset="utf-8"/>\n'
            f"    <title>{esc_title}</title>\n"
            '    <link rel="stylesheet" type="text/css" href="style.css"/>\n'
            "  </head>\n"
            "  <body>\n"
            f"    <h2>{esc_title}</h2>{paragraphs_block}\n"
            "  </body>\n"
            "</html>\n"
        )
