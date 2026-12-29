"""DEV-1069 — Tester UAT reads a file the app gives to download: its name, size and kind, and the text of a text file;
any other file by its kind and size. How much it reads is a setting.

29.12.2026, Chat Desk at Tibor's: the card „Stiahnutie chatu ako Markdown“ ended „Pre človeka“ — the click went
through, but the downloaded file nobody could open. The Director's goal: „našou úlohou je dosiahnuť, aby automatizovaný
tester UAT-u vedel otestovať úplne všetko.“ Approved in the package 6.3.0.
"""

from __future__ import annotations

import json
from pathlib import Path

from backend.config.settings import settings
from backend.services.skusac import browser, tools
from tests.test_DEV978_the_fenced_browser_of_skusac import CONFIG, _worker, worker_module  # noqa: F401 — fixture

CHARTER = Path(__file__).resolve().parents[1] / "templates" / "skusac-charter.md"
CHAT = "# Chat s Tiborom\n\n**Tibor:** Dobrý deň, čo nové?\n**Agent:** Všetko beží.\n"


class _Download:
    def __init__(self, path: Path | None, name: str = "chat.md") -> None:
        self._path = path
        self.suggested_filename = name
        self.url = "https://uat-tibi-chat-desk.icc.sk/api/v1/chats/7/export"

    def path(self):
        if self._path is None:
            raise OSError("the download was cancelled")
        return str(self._path)


def _downloaded(worker_module, tmp_path: Path, data: bytes, name: str = "chat.md", **config) -> dict:  # noqa: F811
    file = tmp_path / name
    file.write_bytes(data)
    worker = worker_module.Worker(_worker(worker_module)._open_context, {**CONFIG, **config})
    worker._note("downloads", _Download(file, name))
    [said] = worker._drain()["downloads"]
    return said


# -- what a file is ---------------------------------------------------------------------------------------------------


def test_a_text_file_is_read_whole_with_its_letters(worker_module, tmp_path) -> None:  # noqa: F811
    data = CHAT.encode()

    said = _downloaded(worker_module, tmp_path, data, download_limit=1000, text_limit=1000)

    assert said == {"file": "chat.md", "bytes": len(data), "url": _Download(None).url, "kind": "text", "text": CHAT}


def test_a_text_file_with_a_byte_order_mark_is_text_without_it(worker_module, tmp_path) -> None:  # noqa: F811
    said = _downloaded(worker_module, tmp_path, b"\xef\xbb\xbfmeno;suma\nEMOS;12,40\n", "export.csv", text_limit=1000)

    assert (said["kind"], said["text"]) == ("text", "meno;suma\nEMOS;12,40\n")


def test_a_file_longer_than_the_setting_is_read_in_its_first_part(worker_module, tmp_path) -> None:  # noqa: F811
    data = ("č" * 100).encode()  # 200 bytes, each letter two

    said = _downloaded(worker_module, tmp_path, data, download_limit=65, text_limit=1000)

    # 65 bytes end inside the 33rd letter: the 32 whole ones are read, and the answer says how much was read
    assert (said["kind"], said["text"], said["read_bytes"], said["bytes"]) == ("text", "č" * 32, 65, 200)


def test_the_text_is_cut_to_the_answers_limit(worker_module, tmp_path) -> None:  # noqa: F811
    said = _downloaded(worker_module, tmp_path, CHAT.encode(), download_limit=1000, text_limit=20)

    assert said["text"] == CHAT[:20] + f"\n… (skrátené, spolu {len(CHAT)} znakov)"
    assert "read_bytes" not in said


def test_a_pdf_an_image_and_an_archive_are_said_by_their_kind_without_text(worker_module, tmp_path) -> None:  # noqa: F811
    for data, kind in (
        (b"%PDF-1.7\n%\xe2\xe3\xcf\xd3\n", "PDF dokument"),
        (b"\x89PNG\r\n\x1a\n\x00\x00", "obrázok PNG"),
        (b"PK\x03\x04\x14\x00", "archív ZIP (aj DOCX, XLSX, ODS)"),
        (b"\xff\xd8\xff\xe0\x00\x10JFIF", "obrázok JPEG"),
    ):
        said = _downloaded(worker_module, tmp_path, data, "subor.bin", text_limit=1000)
        assert (said["kind"], "text" in said) == (kind, False), kind


def test_bytes_that_are_no_text_are_a_binary_file(worker_module, tmp_path) -> None:  # noqa: F811
    for data in (b"meno\x00\x01\x02suma", b"\xc3\x28 nie je UTF-8, hoci je to kratke"):
        said = _downloaded(worker_module, tmp_path, data, "subor.dat", text_limit=1000)
        assert (said["kind"], "text" in said) == ("binárny súbor", False), data


def test_a_cancelled_download_keeps_its_name_and_says_nothing_else(worker_module) -> None:  # noqa: F811
    worker = _worker(worker_module)
    worker._note("downloads", _Download(None))

    [said] = worker._drain()["downloads"]

    assert said == {"file": "chat.md", "bytes": None, "url": _Download(None).url}


def test_a_password_typed_before_is_hidden_in_a_downloaded_text_too(worker_module, tmp_path) -> None:  # noqa: F811
    said = _downloaded(worker_module, tmp_path, b"login: skusac\nheslo: Tajne-Heslo-77\n", "udaje.txt", text_limit=1000)

    assert worker_module.masked({"downloads": [said]}, {"Tajne-Heslo-77"})["downloads"][0]["text"] == (
        "login: skusac\nheslo: ••••••\n"
    )


# -- what the agent reads ---------------------------------------------------------------------------------------------


def test_the_agent_reads_each_download_in_words_and_the_text_under_it() -> None:
    answer = {
        "ok": True,
        "downloads": [
            {"file": "chat.md", "bytes": 1260, "url": "u", "kind": "text", "text": CHAT},
            {"file": "velky.csv", "bytes": 3 * 2**20, "url": "u", "kind": "text", "text": "a;b", "read_bytes": 1024},
            {"file": "faktura.pdf", "bytes": 812, "url": "u", "kind": "PDF dokument"},
            {"file": "zrusene.md", "bytes": None, "url": "u"},
        ],
    }

    assert tools.said(answer).split("\n", 1) == [
        "Stiahnuté súbory:",
        f"- chat.md (1,2 kB, text) — obsah:\n{CHAT}\n"
        "- velky.csv (3,0 MB, text), prečítaných prvých 1,0 kB — obsah:\na;b\n"
        "- faktura.pdf (812 B, PDF dokument) — obsah nie je text, stroj ho neprečíta\n"
        "- zrusene.md (veľkosť neznáma) — súbor sa nepodarilo prečítať",
    ]


def test_the_other_events_are_said_as_before() -> None:
    assert tools.said({"ok": True, "new_tabs": ["https://a", "https://b"]}) == "Nové karty: https://a; https://b"


# -- the setting and the charter --------------------------------------------------------------------------------------


def test_the_browser_reads_as_much_as_the_setting_says(monkeypatch) -> None:
    monkeypatch.setattr(settings, "skusac_download_read_kb", 7)

    argv = browser.browser_argv("n", "r", "net", ["uat-icc-manager.icc.sk"])

    assert json.loads(argv[-1])["download_limit"] == 7 * 1024


def test_the_charter_tells_the_agent_where_a_downloaded_file_is_said() -> None:
    text = " ".join(CHARTER.read_text(encoding="utf-8").split())

    assert f"odpoveď vypíše „{tools._EVENTS['downloads']}“" in text
    assert "pri textovom súbore (Markdown, CSV, JSON, TXT) aj jeho obsah" in text
