"""EpubBuilder ve EpubWorker için birim testleri."""

import os
import posixpath
import xml.etree.ElementTree as ET
import zipfile

from core.epub_builder import EpubBuilder
from core.workers.epub_worker import EpubWorker


_OPF_NS = {"opf": "http://www.idpf.org/2007/opf", "dc": "http://purl.org/dc/elements/1.1/"}
_CONTAINER_NS = {"c": "urn:oasis:names:tc:opendocument:xmlns:container"}
_XHTML_NS = {"x": "http://www.w3.org/1999/xhtml"}
_NCX_NS = {"n": "http://www.daisy.org/z3986/2005/ncx/"}


def test_epub_zip_structure_and_mimetype(tmp_path):
    """(a) ZIP geçerli olmalı, mimetype ilk girdi ve ZIP_STORED olmalıdır."""
    out = tmp_path / "book.epub"
    builder = EpubBuilder(title="Deneme Kitap", language="tr", author="Yazar")
    builder.add_chapter("Bölüm 1", ["İlk paragraf.", "İkinci paragraf."])
    builder.write(out)

    assert out.exists()
    assert zipfile.is_zipfile(out)

    with zipfile.ZipFile(out, "r") as zf:
        infos = zf.infolist()
        assert len(infos) > 0
        assert infos[0].filename == "mimetype"
        assert infos[0].compress_type == zipfile.ZIP_STORED
        assert zf.read("mimetype") == b"application/epub+zip"


def test_epub_xml_files_parseable(tmp_path):
    """(b) container.xml, content.opf, nav.xhtml, toc.ncx ve bölümler XML olarak ayrıştırılabilmelidir."""
    out = tmp_path / "parse.epub"
    builder = EpubBuilder(title="Test Kitap", language="tr", author="Test Yazar")
    builder.add_chapter("Giriş", ["Merhaba dünya."])
    builder.add_chapter("Gelişme", ["İkinci bölüm metni."])
    builder.write(out)

    with zipfile.ZipFile(out, "r") as zf:
        for name in (
            "META-INF/container.xml",
            "OEBPS/content.opf",
            "OEBPS/nav.xhtml",
            "OEBPS/toc.ncx",
            "OEBPS/chapter_1.xhtml",
            "OEBPS/chapter_2.xhtml",
        ):
            data = zf.read(name).decode("utf-8")
            root = ET.fromstring(data)
            assert root is not None

        container = ET.fromstring(zf.read("META-INF/container.xml"))
        rootfile = container.find(".//c:rootfile", _CONTAINER_NS)
        assert rootfile is not None
        assert rootfile.attrib["full-path"] == "OEBPS/content.opf"
        assert rootfile.attrib["media-type"] == "application/oebps-package+xml"


def test_manifest_spine_and_zip_consistency(tmp_path):
    """(c) Manifest ile ZIP içeriği ve spine ile manifest tutarlı olmalıdır."""
    out = tmp_path / "consistent.epub"
    builder = EpubBuilder(title="Tutarlılık", language="tr", author="Yazar", identifier="urn:uuid:test-123")
    builder.add_chapter("Bölüm 1", ["Satır 1"])
    builder.add_chapter("Bölüm 2", ["Satır 2"])
    builder.write(out)

    with zipfile.ZipFile(out, "r") as zf:
        namelist = set(zf.namelist())
        opf = ET.fromstring(zf.read("OEBPS/content.opf"))

        dc_id = opf.find(".//dc:identifier", _OPF_NS)
        assert dc_id is not None and dc_id.text == "urn:uuid:test-123"

        modified = opf.find(".//opf:meta[@property='dcterms:modified']", _OPF_NS)
        assert modified is not None and modified.text and modified.text.endswith("Z")

        manifest_ids = {}
        for item in opf.findall(".//opf:manifest/opf:item", _OPF_NS):
            item_id = item.attrib["id"]
            href = item.attrib["href"]
            manifest_ids[item_id] = href
            zip_member = posixpath.normpath(posixpath.join("OEBPS", href))
            assert zip_member in namelist, f"Manifest öğesi ZIP içinde yok: {zip_member}"

        spine_refs = [
            ref.attrib["idref"]
            for ref in opf.findall(".//opf:spine/opf:itemref", _OPF_NS)
        ]
        assert spine_refs == ["chapter_1", "chapter_2", "nav"]
        for idref in spine_refs:
            assert idref in manifest_ids, f"Spine öğesi manifestte yok: {idref}"

        nav_itemref = opf.find(".//opf:spine/opf:itemref[@idref='nav']", _OPF_NS)
        assert nav_itemref is not None
        assert nav_itemref.attrib.get("linear") == "no"


def test_special_chars_quotes_and_emoji_escaped(tmp_path):
    """(d) &, <, >, tırnaklar ve emoji içeren metinler geçerli XML üretmelidir."""
    out = tmp_path / "special.epub"
    tricky_title = 'A & B <Test> "Çift" \'Tek\' 🚀'
    tricky_author = 'Yazar & Co. <dev@example.com> "TR"'
    tricky_chap = 'Bölüm 1: <Başlangıç> & "Söz" 🌟'
    tricky_para = 'Metin: 2 < 3 & 5 > 4, "alıntı", \'tek\', emoji: 📖✨'

    builder = EpubBuilder(title=tricky_title, language="tr", author=tricky_author)
    builder.add_chapter(tricky_chap, [tricky_para])
    builder.write(out)

    with zipfile.ZipFile(out, "r") as zf:
        opf = ET.fromstring(zf.read("OEBPS/content.opf"))
        assert opf.find(".//dc:title", _OPF_NS).text == tricky_title
        assert opf.find(".//dc:creator", _OPF_NS).text == tricky_author

        chap = ET.fromstring(zf.read("OEBPS/chapter_1.xhtml"))
        h2 = chap.find(".//x:h2", _XHTML_NS)
        p = chap.find(".//x:p", _XHTML_NS)
        assert h2 is not None and h2.text == tricky_chap
        assert p is not None and p.text == tricky_para

        nav = ET.fromstring(zf.read("OEBPS/nav.xhtml"))
        a_tag = nav.find(".//x:nav//x:a", _XHTML_NS)
        assert a_tag is not None and a_tag.text == tricky_chap

        ncx = ET.fromstring(zf.read("OEBPS/toc.ncx"))
        ncx_text = ncx.find(".//n:navPoint/n:navLabel/n:text", _NCX_NS)
        assert ncx_text is not None and ncx_text.text == tricky_chap


def test_control_characters_stripped(tmp_path):
    """(e) XML 1.0 için geçersiz kontrol karakterleri temizlenmelidir."""
    out = tmp_path / "control.epub"
    dirty_text = "Merhaba\x00\x01\x08\x0b\x0c\x0e\x1f\ufffe\uffff Dünya\tSon"
    builder = EpubBuilder(title="Kontrol\x00Test", language="tr", author="Yazar\x07")
    builder.add_chapter("Bölüm\x1f1", [dirty_text])
    builder.write(out)

    with zipfile.ZipFile(out, "r") as zf:
        chap = ET.fromstring(zf.read("OEBPS/chapter_1.xhtml"))
        p = chap.find(".//x:p", _XHTML_NS)
        assert p is not None
        assert p.text == "Merhaba Dünya\tSon"

        opf = ET.fromstring(zf.read("OEBPS/content.opf"))
        assert opf.find(".//dc:title", _OPF_NS).text == "KontrolTest"
        assert opf.find(".//dc:creator", _OPF_NS).text == "Yazar"


def test_zero_chapters_and_empty_paragraphs(tmp_path):
    """(f) 0 bölüm ve boş paragraf davranışları belirli ve geçerli olmalıdır."""
    empty_book = tmp_path / "empty.epub"
    builder = EpubBuilder(title="Boş Kitap", language="tr")
    builder.write(empty_book)

    with zipfile.ZipFile(empty_book, "r") as zf:
        opf = ET.fromstring(zf.read("OEBPS/content.opf"))
        spine_refs = [
            ref.attrib["idref"]
            for ref in opf.findall(".//opf:spine/opf:itemref", _OPF_NS)
        ]
        assert spine_refs == ["nav"]
        assert ET.fromstring(zf.read("OEBPS/nav.xhtml")) is not None
        assert ET.fromstring(zf.read("OEBPS/toc.ncx")) is not None

    blank_paras_book = tmp_path / "blank_paras.epub"
    builder2 = EpubBuilder(title="Paragraf Test", language="tr")
    builder2.add_chapter("Bölüm 1", ["", "   ", "\t\n", "Gerçek paragraf", "  "])
    builder2.write(blank_paras_book)

    with zipfile.ZipFile(blank_paras_book, "r") as zf:
        chap = ET.fromstring(zf.read("OEBPS/chapter_1.xhtml"))
        ps = chap.findall(".//x:p", _XHTML_NS)
        assert len(ps) == 1
        assert ps[0].text == "Gerçek paragraf"


def test_consecutive_writes_same_path(tmp_path):
    """(g) Aynı yola iki ardışık yazım hata vermemeli ve dosyayı güncellemelidir."""
    out = tmp_path / "overwrite.epub"

    b1 = EpubBuilder(title="İlk Sürüm", language="tr")
    b1.add_chapter("Bölüm 1", ["Eski metin"])
    b1.write(out)

    b2 = EpubBuilder(title="İkinci Sürüm", language="tr")
    b2.add_chapter("Bölüm 1", ["Yeni metin"])
    b2.add_chapter("Bölüm 2", ["Ek metin"])
    b2.write(out)

    with zipfile.ZipFile(out, "r") as zf:
        opf = ET.fromstring(zf.read("OEBPS/content.opf"))
        assert opf.find(".//dc:title", _OPF_NS).text == "İkinci Sürüm"
        assert "OEBPS/chapter_2.xhtml" in zf.namelist()
        chap1 = ET.fromstring(zf.read("OEBPS/chapter_1.xhtml"))
        assert chap1.find(".//x:p", _XHTML_NS).text == "Yeni metin"

    leftover_tmps = [p for p in tmp_path.iterdir() if p.name.startswith(".epub_tmp_")]
    assert leftover_tmps == []


def test_epub_worker_generates_valid_epub(tmp_path):
    """EpubWorker geçici dizinde geçerli EPUB üretmeli ve sinyalleri yaymalıdır."""
    chap1 = tmp_path / "translated_001_giris.txt"
    chap1.write_text("Birinci satır & <test>\n\nİkinci satır 🚀", encoding="utf-8")

    out_dir = tmp_path / "out"
    out_dir.mkdir()

    worker = EpubWorker(
        file_paths=[os.fspath(chap1)],
        output_folder=os.fspath(out_dir),
        project_name="DenemeRoman",
        first_chapter=1,
        last_chapter=1,
    )
    progress_events = []
    finished_msgs = []
    error_msgs = []
    worker.progress.connect(lambda i, t: progress_events.append((i, t)))
    worker.finished.connect(finished_msgs.append)
    worker.error.connect(error_msgs.append)

    worker.run()

    assert error_msgs == []
    assert progress_events == [(1, 1)]
    assert len(finished_msgs) == 1
    assert "DenemeRoman-1-1.epub" in finished_msgs[0]

    expected_epub = out_dir / "DenemeRoman-1-1.epub"
    assert expected_epub.exists()
    with zipfile.ZipFile(expected_epub, "r") as zf:
        assert zf.infolist()[0].filename == "mimetype"
        chap_xml = ET.fromstring(zf.read("OEBPS/chapter_1.xhtml"))
        ps = chap_xml.findall(".//x:p", _XHTML_NS)
        assert [p.text for p in ps] == ["Birinci satır & <test>", "İkinci satır 🚀"]
