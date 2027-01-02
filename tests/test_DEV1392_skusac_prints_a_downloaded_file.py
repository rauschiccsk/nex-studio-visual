"""DEV-1392 — Tester UAT prints a downloaded file as a person prints it: a document (ODT, DOCX, ODS, XLSX) first to
PDF by LibreOffice, then the fonts the file asks for, the fonts of the print and its pages as pictures. It all runs in
the fenced browser, not in the backend — the file is what the app tried made.

02.01.2027, Orthodox Typikon 1.5.1: „Súbory na tlač sú v písme Arial aj na tlačiarni chrámu“ went to a person — „PDF
aj ODT sú binárne súbory, ktorých obsah neprečítam, nemám tlačiareň ani Word či LibreOffice.“ Director: „…vieme mu
dať virtuálnu tlačiareň?“ — and to the virtual print: „Súhlasím, založ tiket…“
"""

from __future__ import annotations

import base64
import os
import zipfile
from pathlib import Path

import pytest

from backend.services.poradca.mcp_server import ToolOutput
from backend.services.skusac import browser, step_words, tools
from tests.test_DEV978_the_fenced_browser_of_skusac import CONFIG, _FakeProcess, _worker, worker_module  # noqa: F401
from tests.test_DEV1069_skusac_reads_a_downloaded_file import _Download

CHARTER = Path(__file__).resolve().parents[1] / "templates" / "skusac-charter.md"
ROOT = Path(__file__).resolve().parents[1]
#: What pdffonts says of a sheet of the day (the layout of poppler 24).
PDFFONTS = """name                                 type              encoding         emb sub uni object ID
------------------------------------ ----------------- ---------------- --- --- --- ---------
ABCDEF+ArialMT                       CID TrueType      Identity-H       yes yes yes      9  0
LiberationSans                       TrueType          WinAnsi          yes no  no      12  0
"""
PNG = b"\x89PNG\r\n\x1a\nstrana"


def _odt(path: Path) -> Path:
    with zipfile.ZipFile(path, "w") as odt:
        odt.writestr("mimetype", "application/vnd.oasis.opendocument.text")
        odt.writestr("styles.xml", '<style:font-face style:name="Arial" svg:font-family="Arial"/>')
        odt.writestr("content.xml", '<style:font-face svg:font-family="&apos;Liberation Serif&apos;"/>')
    return path


def _programs(worker_module, monkeypatch, pages: int = 6) -> list[list[str]]:  # noqa: F811
    """The print's programs as the image has them: LibreOffice makes the PDF, poppler tells and draws its pages."""
    ran: list[list[str]] = []

    def program(argv, what):
        ran.append(list(argv))
        if argv[0] == "soffice":
            out = argv[argv.index("--outdir") + 1]
            os.makedirs(out, exist_ok=True)
            Path(out, "den.pdf").write_bytes(b"%PDF-1.7 vytlacene")
            return ""
        if argv[0] == "pdfinfo":
            return f"Producer: x\nPages:          {pages}\n"
        if argv[0] == "pdftoppm":
            first, last, prefix = int(argv[argv.index("-f") + 1]), int(argv[argv.index("-l") + 1]), argv[-1]
            for page in range(first, last + 1):
                Path(f"{prefix}-{page}.png").write_bytes(PNG + str(page).encode())
            return ""
        if argv[0] == "pdffonts":
            return PDFFONTS
        raise AssertionError(argv)

    monkeypatch.setattr(worker_module, "_program", program)
    return ran


def _downloaded(worker_module, tmp_path: Path, name: str, data: bytes | None = None, path: Path | None = None):  # noqa: F811
    file = path or tmp_path / "playwright-download"
    if data is not None:
        file.write_bytes(data)
    worker = worker_module.Worker(_worker(worker_module)._open_context, CONFIG)
    worker._note("downloads", _Download(file, name))
    worker._drain()
    return worker


# -- the browser prints -----------------------------------------------------------------------------------------------


def test_a_pdf_is_printed_with_its_fonts_and_its_first_four_pages(worker_module, monkeypatch, tmp_path) -> None:  # noqa: F811
    ran = _programs(worker_module, monkeypatch)
    worker = _downloaded(worker_module, tmp_path, "2027-01-03_den.pdf", b"%PDF-1.7 harok dna")

    said = worker.op_print_file("2027-01-03_den.pdf")

    assert said["print"] == {
        "file": "2027-01-03_den.pdf",
        "pages": 6,
        "first": 1,
        "last": 4,
        "asked_fonts": [],
        "fonts": [
            {"name": "ArialMT", "type": "CID TrueType", "embedded": True, "subset": True},
            {"name": "LiberationSans", "type": "TrueType", "embedded": True, "subset": False},
        ],
    }
    assert [base64.b64decode(p) for p in said["pngs"]] == [PNG + b"1", PNG + b"2", PNG + b"3", PNG + b"4"]
    assert [argv[0] for argv in ran] == ["pdfinfo", "pdftoppm", "pdffonts"], "a PDF is printed as it is"
    pdftoppm = ran[1]
    assert pdftoppm[pdftoppm.index("-r") + 1] == str(worker_module.PRINT_DPI)
    assert not any(Path(argv[-1]).parent.exists() for argv in ran[1:2]), "the pictures do not stay in the browser"


def test_the_next_pages_from_first(worker_module, monkeypatch, tmp_path) -> None:  # noqa: F811
    _programs(worker_module, monkeypatch)
    worker = _downloaded(worker_module, tmp_path, "den.pdf", b"%PDF-1.7")

    said = worker.op_print_file("den.pdf", first=5)

    assert (said["print"]["first"], said["print"]["last"], len(said["pngs"])) == (5, 6, 2)
    assert worker.op_print_file("den.pdf", first=99)["print"]["first"] == 6, "past the end: the last page"


def test_a_document_is_printed_by_libreoffice(worker_module, monkeypatch, tmp_path) -> None:  # noqa: F811
    ran = _programs(worker_module, monkeypatch, pages=2)
    worker = _downloaded(worker_module, tmp_path, "2027-01-03_den.odt", path=_odt(tmp_path / "playwright-download"))

    said = worker.op_print_file("2027-01-03_den.odt")

    assert said["print"]["asked_fonts"] == ["Liberation Serif", "Arial"], "content first, then styles"
    soffice = ran[0]
    assert soffice[0] == "soffice" and "--headless" in soffice and soffice[soffice.index("--convert-to") + 1] == "pdf"
    assert Path(soffice[-1]).name == "2027-01-03_den.odt", "printed under its own name, as a person opens it"
    assert any(a.startswith("-env:UserInstallation=file://") for a in soffice), "a profile of its own, in /tmp"
    assert ran[1][0] == "pdfinfo" and ran[1][-1].endswith("den.pdf"), "then the PDF LibreOffice printed"
    assert said["print"]["pages"] == 2


def test_a_file_the_card_did_not_download_or_cannot_be_printed_is_refused(worker_module, monkeypatch, tmp_path) -> None:  # noqa: F811
    ran = _programs(worker_module, monkeypatch)
    worker = _downloaded(worker_module, tmp_path, "export.csv", b"meno;suma\n")

    with pytest.raises(worker_module.Refused) as unknown:
        worker.op_print_file("faktura.pdf")
    assert str(unknown.value) == "Súbor faktura.pdf karta nestiahla; stiahnuté sú: export.csv."
    with pytest.raises(worker_module.Refused) as kind:
        worker.op_print_file("export.csv")
    assert str(kind.value) == worker_module.PRINT_KIND.format(name="export.csv")
    assert ran == []


def test_a_failed_program_is_said_not_raised(worker_module, tmp_path) -> None:  # noqa: F811
    with pytest.raises(worker_module.Refused) as failed:
        worker_module._program(["ls", str(tmp_path / "nie-je")], "den.pdf")
    assert str(failed.value).startswith("Súbor den.pdf sa vytlačiť nedal: ")
    with pytest.raises(worker_module.Refused):
        worker_module._program(["neexistujuci-program-tlace"], "den.pdf")


def test_the_fonts_of_a_docx_and_of_an_xlsx(worker_module, tmp_path) -> None:  # noqa: F811
    docx = tmp_path / "zmluva.docx"
    with zipfile.ZipFile(docx, "w") as z:
        z.writestr("word/fontTable.xml", '<w:fonts><w:font w:name="Arial"/><w:font w:name="Calibri"/></w:fonts>')
    xlsx = tmp_path / "podklad.xlsx"
    with zipfile.ZipFile(xlsx, "w") as z:
        z.writestr("xl/styles.xml", '<font><name val="Calibri"/></font><font><name val="Arial"/></font>')

    assert worker_module.document_fonts(str(docx)) == ["Arial", "Calibri"]
    assert worker_module.document_fonts(str(xlsx)) == ["Calibri", "Arial"]
    assert worker_module.document_fonts(str(tmp_path / "nie-je.odt")) == []


def test_the_browser_keeps_only_the_last_files_to_print(worker_module, tmp_path) -> None:  # noqa: F811
    worker = worker_module.Worker(_worker(worker_module)._open_context, CONFIG)
    for n in range(worker_module.PRINT_KEEP + 3):
        file = tmp_path / f"d{n}"
        file.write_bytes(b"%PDF")
        worker._note("downloads", _Download(file, f"subor-{n}.pdf"))
        worker._drain()

    assert len(worker.downloaded) == worker_module.PRINT_KEEP
    assert "subor-0.pdf" not in worker.downloaded and f"subor-{worker_module.PRINT_KEEP + 2}.pdf" in worker.downloaded


# -- the agent sees the print -----------------------------------------------------------------------------------------


async def test_the_tool_gives_the_agent_the_pages_as_pictures_and_the_fonts_in_words() -> None:
    printed = {
        "file": "2027-01-03_den.odt",
        "pages": 6,
        "first": 1,
        "last": 4,
        "asked_fonts": ["Arial"],
        "fonts": [{"name": "LiberationSans", "type": "TrueType", "embedded": True, "subset": True}],
    }
    fenced = browser.FencedBrowser(["uat-skit-typikon.icc.sk"])
    fenced._proc = _FakeProcess([{"ok": True, "print": printed, "pngs": ["cG5nMQ==", "cG5nMg=="]}])  # type: ignore[assignment]
    card = tools.CardSession(fenced, [], [], lambda name: None)
    [tool] = [t for t in tools.build_tools(card) if t.name == "print_file"]

    said = await tool.handler({"file": "2027-01-03_den.odt"})

    assert fenced._proc.steps == [{"op": "print_file", "name": "2027-01-03_den.odt", "first": 1}]  # type: ignore[attr-defined]
    assert isinstance(said, ToolOutput)
    assert said.images == (("image/png", "cG5nMQ=="), ("image/png", "cG5nMg=="))
    assert said.text.split("\n") == [
        "Výtlačok súboru 2027-01-03_den.odt: strán 6, ukazujem strany 1–4.",
        "Písma, ktoré dokument žiada: Arial.",
        "Písma výtlačku: LiberationSans (TrueType, vložené).",
        "Dokument vytlačil LibreOffice na stroji Testera; písmo, ktoré tu nie je, nahradil podobným — o písme "
        "dokumentu rozhoduje, čo žiada.",
        "Ďalšie strany ukáže print_file s first 5.",
    ]
    assert card.steps == 1
    assert tool.target({"file": "2027-01-03_den.odt"}) == "tlačí súbor 2027-01-03_den.odt"


async def test_a_print_the_browser_refused_is_said_as_a_step_that_failed() -> None:
    fenced = browser.FencedBrowser(["uat-skit-typikon.icc.sk"])
    fenced._proc = _FakeProcess([{"ok": False, "error": "Súbor x.pdf karta nestiahla; stiahnuté sú: nič."}])  # type: ignore[assignment]
    card = tools.CardSession(fenced, [], [], lambda name: None)
    [tool] = [t for t in tools.build_tools(card) if t.name == "print_file"]

    said = await tool.handler({"file": "x.pdf"})

    assert isinstance(said, str) and said.startswith("Krok sa nepodaril: Súbor x.pdf karta nestiahla")


def test_one_page_of_a_pdf_without_a_font_is_said_so() -> None:
    printed = {"file": "sken.pdf", "pages": 1, "first": 1, "last": 1, "asked_fonts": [], "fonts": []}

    assert tools.print_said(printed).split("\n") == [
        "Výtlačok súboru sken.pdf: strán 1, ukazujem strana 1.",
        "Písma výtlačku: žiadne — strany sú len obrázky.",
    ]
    assert step_words.of("print_file")({}) == "tlačí súbor"


def test_the_browser_image_has_the_programs_of_the_print() -> None:
    recipe = (ROOT / "docker" / "skusac-browser" / "Dockerfile").read_text(encoding="utf-8")

    for package in ("poppler-utils", "libreoffice-writer-nogui", "libreoffice-calc-nogui"):
        assert package in recipe


def test_the_charter_tells_tester_to_print_a_file_and_what_it_cannot_see() -> None:
    charter = CHARTER.read_text(encoding="utf-8")

    assert "vytlačíš nástrojom `print_file`" in charter
    assert "o písme dokumentu rozhoduje, čo súbor žiada" in charter
    assert "papier zo skutočnej tlačiarne zákazníka neuvidí" in charter
    assert "Obsah PDF, obrázka či archívu stroj neprečíta" not in charter
