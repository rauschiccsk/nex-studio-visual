"""DEV-1070 — Tester UAT answers the window where an app asks for a folder on the computer: the window picks a new empty
test folder in the browser's private file system, living only in the run's fenced browser; Tester reads what the app
wrote there and writes a file a card needs beforehand.

29.12.2026, Chat Desk at Tibor's: four cards about saving files („Uložiť do súboru s prázdnou cestou“, „Claude uloží
súbor do povoleného priečinka“, „Existujúci súbor sa bez otázky neprepíše“, „Súbor sa bez otázky prepíše len pri celej
ceste“) ended „Pre človeka“ — „Pridať priečinok“ opened a window Tester could not answer. Measured 29.12.2026 in the
browser image: a folder of the private file system is granted, kept in IndexedDB, created, written, appended and asked
whether a file exists, as Chat Desk does. Approved in the package 6.3.0.
"""

from __future__ import annotations

import base64
from pathlib import Path

import pytest

from backend.services.skusac import step_words, tools
from tests.test_DEV978_the_fenced_browser_of_skusac import _worker, worker_module  # noqa: F401 — fixture

CHARTER = Path(__file__).resolve().parents[1] / "templates" / "skusac-charter.md"
APP = "https://uat-mager-inbox.icc.sk/"


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode()


class _FolderPage:
    """The page of an app whose test folders hold ``found``; what the worker asks of it is kept in ``asked``."""

    def __init__(self, found: list[dict], written: bool = True) -> None:
        self.url = APP
        self.found = found
        self.written = written
        self.asked: list[tuple[str, object]] = []

    def evaluate(self, expression: str, arg: object = None):
        self.asked.append((expression, arg))
        return self.written if arg and len(arg) == 4 else self.found


def _on_app(worker_module, found: list[dict], written: bool = True):  # noqa: F811
    worker = _worker(worker_module)
    worker.page = _FolderPage(found, written)
    return worker


# -- the window for a folder ------------------------------------------------------------------------------------------


def test_every_window_answers_the_folder_window_with_a_new_private_test_folder(worker_module) -> None:  # noqa: F811
    worker = _worker(worker_module)
    worker.op_window("skusac", fresh=True)

    for context in worker_module.contexts:
        assert worker_module.FOLDER_SCRIPT in context.init_scripts
    script = worker_module.FOLDER_SCRIPT
    assert "window.showDirectoryPicker = async () =>" in script
    assert 'navigator.storage.getDirectory()).getDirectoryHandle("skusac", { create: true })' in script
    assert "return root.getDirectoryHandle(`Priečinok ${taken + 1}`, { create: true });" in script


# -- reading what the app wrote ---------------------------------------------------------------------------------------


def test_skusac_reads_the_folders_and_the_text_of_each_file(worker_module) -> None:  # noqa: F811
    worker = _on_app(
        worker_module,
        [
            {"path": "Priečinok 1/"},
            {"path": "Priečinok 1/zapisky/"},
            {"path": "Priečinok 1/zapisky/swarm.md", "bytes": 13, "head": _b64("# Roj včiel\n".encode())},
            {"path": "Priečinok 1/obrazok.png", "bytes": 2048, "head": _b64(b"\x89PNG\r\n\x1a\n")},
        ],
    )

    said = worker.op_folder()

    assert said == {
        "folder": [
            {"path": "Priečinok 1/"},
            {"path": "Priečinok 1/zapisky/"},
            {"path": "Priečinok 1/zapisky/swarm.md", "bytes": 13, "kind": "text", "text": "# Roj včiel\n"},
            {"path": "Priečinok 1/obrazok.png", "bytes": 2048, "kind": "obrázok PNG"},
        ]
    }
    [(expression, arg)] = worker.page.asked
    assert (expression, arg) == (worker_module.FOLDER_READ, ["skusac", worker.download_limit])


def test_the_texts_of_all_files_together_keep_to_the_answers_limit(worker_module) -> None:  # noqa: F811
    text = "a" * 15
    worker = _on_app(
        worker_module,
        [{"path": f"Priečinok 1/{n}.txt", "bytes": 15, "head": _b64(text.encode())} for n in (1, 2)],
    )

    first, second = worker.op_folder()["folder"]

    # the limit of one answer (20 in the stand-in's configuration) is shared: the second file gets what is left
    assert (first["text"], second["text"]) == (text, "aaaaa\n… (skrátené, spolu 15 znakov)")


def test_before_an_app_is_open_there_is_no_folder_to_read(worker_module) -> None:  # noqa: F811
    worker = _worker(worker_module)

    with pytest.raises(worker_module.Refused, match="najprv ju otvor"):
        worker.op_folder()


# -- a file a card needs beforehand -----------------------------------------------------------------------------------


def test_a_file_is_written_into_a_picked_folder_and_the_folder_read_after(worker_module) -> None:  # noqa: F811
    worker = _on_app(worker_module, [])

    assert worker.op_folder(folder="Priečinok 1", path="zapisky\\swarm.md", text="pôvodný obsah\n") == {"folder": []}
    assert worker.page.asked == [
        (worker_module.FOLDER_WRITE, ["skusac", "Priečinok 1", ["zapisky", "swarm.md"], "pôvodný obsah\n"]),
        (worker_module.FOLDER_READ, ["skusac", worker.download_limit]),
    ]


def test_a_path_out_of_the_folder_is_refused_before_anything_is_written(worker_module) -> None:  # noqa: F811
    worker = _on_app(worker_module, [])

    for path in ("../mimo.md", "/etc/passwd", "\\\\server\\x", "a/./b.md", ""):
        with pytest.raises(worker_module.Refused, match="bez „..“"):
            worker.op_folder(folder="Priečinok 1", path=path, text="x")
    assert worker.page.asked == []


def test_a_folder_the_app_has_not_picked_yet_is_said_so(worker_module) -> None:  # noqa: F811
    worker = _on_app(worker_module, [], written=False)

    with pytest.raises(worker_module.Refused, match="„Priečinok 9“ aplikácia ešte nevybrala"):
        worker.op_folder(folder="Priečinok 9", path="a.md", text="x")


# -- what the agent reads and how the step is said --------------------------------------------------------------------


def test_the_agent_reads_the_folders_like_downloads() -> None:
    answer = {
        "ok": True,
        "folder": [
            {"path": "Priečinok 1/"},
            {"path": "Priečinok 1/swarm.md", "bytes": 13, "kind": "text", "text": "# Roj včiel\n"},
        ],
    }

    assert tools.said(answer) == (
        "Skúšobné priečinky:\n- Priečinok 1/\n- Priečinok 1/swarm.md (13 B, text) — obsah:\n# Roj včiel\n"
    )
    assert tools.said({"ok": True, "folder": []}) == (
        "Skúšobné priečinky sú prázdne — aplikácia ešte priečinok nevybrala alebo doň nič nezapísala."
    )


async def test_the_folder_tool_reads_or_writes_through_the_browser() -> None:
    steps: list[tuple[str, dict]] = []

    class _Card:
        run_accounts = None

        async def step(self, op: str, **params):
            steps.append((op, params))
            return {"ok": True, "folder": []}

    [folder] = [t for t in tools.build_tools(_Card()) if t.name == "folder"]  # type: ignore[arg-type]

    await folder.handler({})
    await folder.handler({"folder": "Priečinok 1", "path": "zapisky/swarm.md", "text": "obsah"})

    assert steps == [
        ("folder", {}),
        ("folder", {"folder": "Priečinok 1", "path": "zapisky/swarm.md", "text": "obsah"}),
    ]


def test_the_step_is_said_in_words() -> None:
    say = step_words.of("folder")

    assert say({}) == "číta skúšobný priečinok"
    assert say({"folder": "Priečinok 1", "path": "zapisky/swarm.md", "text": "x"}) == (
        "pripravuje v skúšobnom priečinku súbor swarm.md"
    )


def test_the_charter_tells_the_agent_about_the_test_folder() -> None:
    text = " ".join(CHARTER.read_text(encoding="utf-8").split())

    assert (
        "okno aplikácie na výber priečinka (napríklad „Pridať priečinok“) vyberie nový prázdny skúšobný priečinok"
        in text
    )
    assert "prečítaš nástrojom `folder`" in text
