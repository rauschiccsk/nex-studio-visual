"""DEV-978 — the browser of Tester UAT, run INSIDE its fenced container (the official Playwright image).

The backend starts it as ``python3 -c <this source> <configuration as JSON>``, so the container needs no mount at all.
One JSON object per line on stdin is one step; one JSON object per line on stdout is its answer, and nothing else is
printed on stdout. Standard library and Playwright only — the image has nothing else, and this file is never imported
by the backend (:mod:`.browser` reads it as text).

A step names an operation (``{"op": "click", "selector": "role=button[name='Uložiť']"}``); the answer says ``ok`` and
what the page looks like after it: address, title, the tabs, and what went wrong on the way — requests the fence or the
app refused, errors in the console, dialogs, downloads. Selectors are Playwright's (``text=…``, ``role=…[name=…]``,
CSS), and two of a person's words more: ``label=…`` — the field with that label — and ``placeholder=…``. A selector that
matches several elements is refused with the candidates rather than clicked at random.

DEV-983 — a **window** is a browser context of its own: its own cookies and storage, its own tabs. Each of Tester's
accounts signs in in its own window (``window`` with ``fresh``), so a card that needs two people at once — the
administrator takes an app away while the member has it open — is tried as two people, and signing in as the other
account never meets the first one's session. Until 29.12.2026 the browser had one context: the second sign-in found the
administrator still signed in and failed, and a card for two people ended as a false „Nefunguje“.
"""

import base64
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from urllib.parse import urlsplit

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import sync_playwright

#: How many failed requests, console errors, dialogs, downloads and new tabs one answer reports at most.
EVENTS_LIMIT = 30
#: DEV-1002 — Tester trying another app does not change the customer's NEX Manager: the browser lets through only
#: signing in and out, opening an app, and its own two accounts put into a group or given an app (the charter's
#: preparing of its accounts). 29.12.2026, Chat Desk at Tibor's: Tester registered the app in NEX Manager and granted
#: it, to get past a door that was the cockpit's to open. Any other write is answered as NEX Manager answers a refusal.
GUARD_CODE = "SKUSAC-ENVIRONMENT"
GUARD_REFUSED = (
    "Tester v NEX Manageri zákazníka nemení prostredie — registráciu aplikácií, skupiny, oprávnenia skupín ani kontá a "
    "oprávnenia iných ľudí. Karta, ktorá to potrebuje, je pre človeka."
)
GUARD_OPEN_WRITES = ("/api/v1/auth/login", "/api/v1/auth/logout")
#: DEV-1299 — the language of Tester's OWN account (nex-app-kit ``PUT /api/v1/auth/language`` changes only the account
#: signed in, its body is the language alone): a card about a translation switches it in NEX Manager → Moje konto, and
#: the cockpit switches it back after the card (``accounts.restore_language``). 31.12.2026, NEX DualBook 0.9.1 and 0.9.2
#: at MÁGERSTAV: the switch to Magyar was refused and the card ended for a person.
OWN_LANGUAGE = "/api/v1/auth/language"
GUARD_LAUNCH = "/api/v1/module-launch/"
READS = ("GET", "HEAD", "OPTIONS")
#: DEV-1069 — a downloaded file's kind by its first bytes. A file none of them begins and that reads as UTF-8 is text,
#: and its text goes to the agent; any other is said by its kind and size. 29.12.2026, Chat Desk at Tibor's: the card
#: „Stiahnutie chatu ako Markdown“ ended for a person — the click went through, the file nobody could open.
FILE_KINDS = (
    (b"%PDF", "PDF dokument"),
    (b"PK\x03\x04", "archív ZIP (aj DOCX, XLSX, ODS)"),
    (b"\x89PNG", "obrázok PNG"),
    (b"\xff\xd8\xff", "obrázok JPEG"),
    (b"GIF8", "obrázok GIF"),
    (b"\x1f\x8b", "archív GZIP"),
)
TEXT_KIND = "text"
BINARY_KIND = "binárny súbor"
#: A file read only in part may end inside a letter — UTF-8 writes one in at most four bytes.
UTF8_LONGEST = 4
#: DEV-1074 — the header a machine interface of the apps takes its key in (nex-app-kit's ``X-Api-Key``).
API_KEY_HEADER = "X-Api-Key"
#: The longest a step may wait on purpose (``wait``) — a longer wait is a test that waits for nothing.
WAIT_LIMIT_MS = 10000
#: How long a step waits for the network to calm down after it; an app that polls never calms, so it is not an error.
SETTLE_MS = 5000
#: The window sizes a step may ask for — from the smallest phone to a large monitor.
WIDTH_RANGE = (320, 3840)
HEIGHT_RANGE = (480, 2400)
#: DEV-1132 — where on the screen a step may put the window's top left corner: on a screen of the largest size above.
LEFT_RANGE = (0, WIDTH_RANGE[1])
TOP_RANGE = (0, HEIGHT_RANGE[1])
#: A value typed into a password field is hidden in every later answer — the accessibility tree shows a field's value
#: (measured 28.12.2026 on NEX Manager's login). Shorter values are a test's input, not a secret, and hiding them would
#: garble every word they occur in.
HIDDEN_MIN_LENGTH = 6
MASK = "••••••"
#: A browser without a screen shows every page at once: no tab is ever hidden and ``visibilitychange`` never fires, so
#: an app that checks again when its tab comes back (NEX Legal Watch's access, DEV-983) would never be asked. Each page
#: of a window gets this before its first script: the page the steps go to is the one visible page, as on a person's
#: screen — going to another tab or window hides the one left and shows the one gone to.
VISIBILITY_SCRIPT = """(() => {
  if (window.__skusacShow) return;
  let state = "visible";
  Object.defineProperty(Document.prototype, "visibilityState", { configurable: true, get: () => state });
  Object.defineProperty(Document.prototype, "hidden", { configurable: true, get: () => state !== "visible" });
  Object.defineProperty(window, "__skusacShow", {
    value: (visible) => {
      const next = visible ? "visible" : "hidden";
      if (next === state) return false;
      state = next;
      document.dispatchEvent(new Event("visibilitychange"));
      window.dispatchEvent(new Event(visible ? "focus" : "blur"));
      return true;
    },
  });
})();"""
SHOW = "visible => window.__skusacShow ? window.__skusacShow(visible) : null"
#: DEV-1070 — a browser without a screen cannot answer the window where a person picks a folder on their computer
#: (``showDirectoryPicker``, the File System Access API). Each page of a window gets this before its first script: the
#: window picks a new empty test folder in the browser's private file system (Origin Private File System) — a real
#: folder the app reads and writes as a person's, living only in the run's fenced browser and gone with it; each pick is
#: a new one, „Priečinok 1“, „Priečinok 2“ … 29.12.2026, Chat Desk at Tibor's: four cards about saving files ended for a
#: person — „Pridať priečinok“ opened a window Tester could not answer. Measured 29.12.2026 in the browser image: the
#: folder is granted, kept in IndexedDB, created, written, appended and asked whether a file exists, as Chat Desk does.
#: DEV-1071 — Firefox has no such window, and a card that runs in Firefox tries exactly a browser without folders: the
#: script is given only to the browsers that have the window themselves.
FOLDER_ENGINES = ("chromium",)
#: How each browser of the image is launched (DEV-1071): Chromium in a container wants its shared memory off /dev/shm.
ENGINE_ARGS = {"chromium": ["--disable-dev-shm-usage"], "firefox": []}
#: DEV-1132 — what each browser's window may do with the clipboard. 30.12.2026, Author Asistent 1.2.0 and NEX Team
#: Calendar 0.4.1: „kopírovanie do schránky v testovacom prehliadači nemá povolenie“ — the button „Kopírovať“ was
#: refused and the cards ended for a person. Measured 30.12.2026 on Chromium 145 without a screen (the build of the
#: image): without both permissions a copy by a click is refused (NotAllowedError) and so is reading it; with them the
#: copy goes through, ``navigator.clipboard.readText()`` reads it and Control+V pastes it. Playwright has neither
#: permission for Firefox (its list of Firefox's permissions has no clipboard; asked for one it raises „Unknown
#: permission“).
ENGINE_PERMISSIONS = {"chromium": ["clipboard-read", "clipboard-write"], "firefox": []}
CLIPBOARD = "() => navigator.clipboard.readText()"
CLIPBOARD_REFUSED = (
    "Schránku prečíta Tester len v prehliadači Chromium; v tomto prehliadači okno schránku čítať nesmie."
)
#: DEV-1132 — the browsers whose window Tester moves and sizes through the DevTools protocol (Browser.setWindowBounds);
#: Playwright gives Firefox no such door. NEX DualBook 0.8.3, „Okno z NEX Managera si pamätá polohu a veľkosť“: „okno
#: nemá ako presunúť ani zmeniť“. Measured 30.12.2026 on Chromium 145 without a screen, in a window opened as NEX
#: Manager opens an app: the bounds move what the page sees (screenX, screenY, outerWidth, outerHeight), the size of the
#: page then follows them and the page hears one resize — the app saved its window's place and size. The app's OWN
#: window.moveTo and window.resizeTo the browser without a screen does not do (the window stayed at 0,0 and 800×600).
PLACE_ENGINES = ("chromium",)
PLACE_REFUSED = "Okno presunie a zmení Tester len v prehliadači Chromium."
#: DEV-1381 — ``fill_password`` into a field that shows what is typed.
PASSWORD_FIELD_ONLY = "Heslo konta vložím len do poľa na heslo (také, čo písané skrýva)."
#: DEV-1379 — a window of a phone with a finger instead of a mouse (Playwright ``has_touch`` and ``is_mobile``; the
#: page then sees ``pointer: coarse``, no hover and touch events): Chromium only — Firefox has no ``is_mobile``.
TOUCH_ENGINES = ("chromium",)
TOUCH_VIEWPORT = {"width": 390, "height": 844}
TOUCH_REFUSED = "Dotykové okno telefónu otvorí Tester len v prehliadači Chromium."
TAP_REFUSED = "Ťuknúť vieš len v dotykovom okne telefónu — otvor ho prihlásením s dotykom (sign_in, touch)."
WINDOW_SEEN = "() => ({ left: screenX, top: screenY, width: outerWidth, height: outerHeight })"
FOLDER_ROOT = "skusac"
FOLDER_NAME = "Priečinok"
FOLDER_SCRIPT = """(() => {
  if (!navigator.storage || !navigator.storage.getDirectory) return;
  window.showDirectoryPicker = async () => {
    const root = await (await navigator.storage.getDirectory()).getDirectoryHandle("%(root)s", { create: true });
    let taken = 0;
    for await (const _ of root.keys()) taken += 1;
    return root.getDirectoryHandle(`%(name)s ${taken + 1}`, { create: true });
  };
})();""" % {"root": FOLDER_ROOT, "name": FOLDER_NAME}
#: Every folder and file in the test folders of the page's app, a file with its size and first bytes (base64).
FOLDER_READ = """async ([rootName, limit]) => {
  const found = [];
  let root;
  try {
    root = await (await navigator.storage.getDirectory()).getDirectoryHandle(rootName);
  } catch {
    return found;
  }
  const walk = async (dir, path) => {
    const entries = [];
    for await (const entry of dir.entries()) entries.push(entry);
    entries.sort(([a], [b]) => a.localeCompare(b));
    for (const [name, handle] of entries) {
      const at = path ? `${path}/${name}` : name;
      if (handle.kind === "directory") {
        found.push({ path: `${at}/` });
        await walk(handle, at);
        continue;
      }
      const file = await handle.getFile();
      const bytes = new Uint8Array(await file.slice(0, limit).arrayBuffer());
      let binary = "";
      for (let i = 0; i < bytes.length; i += 0x8000) binary += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
      found.push({ path: at, bytes: file.size, head: btoa(binary) });
    }
  };
  await walk(root, "");
  return found;
}"""
#: Write a text file at ``parts`` under a test folder the app picked; false when the folder is not picked yet.
FOLDER_WRITE = """async ([rootName, folder, parts, text]) => {
  let dir;
  try {
    const root = await (await navigator.storage.getDirectory()).getDirectoryHandle(rootName);
    dir = await root.getDirectoryHandle(folder);
  } catch {
    return false;
  }
  for (const part of parts.slice(0, -1)) dir = await dir.getDirectoryHandle(part, { create: true });
  const file = await dir.getFileHandle(parts[parts.length - 1], { create: true });
  const writable = await file.createWritable();
  await writable.write(text);
  await writable.close();
  return true;
}"""
#: Operations after which the answer carries the page's accessibility tree — the ones that change what is on it.
TREE_AFTER = {"open", "click", "press", "select", "check", "back", "reload", "tab", "window", "read", "upload"}
#: The window the browser starts in, before any account signs in.
FIRST_WINDOW = "úvod"
#: How many windows one card may open — one per account and the first one.
WINDOWS_LIMIT = 4
#: The languages a window's browser may speak (``Accept-Language``, ``navigator.language``, the date fields): Slovak as
#: the people at the customers, English for a card that checks an app in an English browser (DEV-983).
LOCALES = ("sk-SK", "en-US")
#: Where a file of the version's test set is put before a form takes it — the container's own /tmp.
UPLOAD_DIR = "/tmp/skusac-upload"


class Refused(Exception):
    """A step the browser will not do — said to the agent as it is."""


def say(answer):
    sys.stdout.write(json.dumps(answer, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def masked(value, hidden):
    """``value`` with every hidden string replaced — through lists and objects, so no escaping can let one through."""
    if isinstance(value, str):
        for secret in hidden:
            value = value.replace(secret, MASK)
        return value
    if isinstance(value, list):
        return [masked(item, hidden) for item in value]
    if isinstance(value, dict):
        return {key: masked(item, hidden) for key, item in value.items()}
    return value


def clip(text, limit):
    text = text or ""
    return text if len(text) <= limit else text[:limit] + f"\n… (skrátené, spolu {len(text)} znakov)"


def file_said(head, size, text_limit):
    """DEV-1069 — what a downloaded file is, from ``head`` (its first bytes, or all of it): its kind, and its text when
    it is text — ``read_bytes`` says how much was read of a file read only in part."""
    for magic, kind in FILE_KINDS:
        if head.startswith(magic):
            return {"kind": kind}
    complete = size <= len(head)
    try:
        text = head.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        if complete or exc.start < len(head) - (UTF8_LONGEST - 1):
            return {"kind": BINARY_KIND}
        text = head[: exc.start].decode("utf-8-sig")
    if "\x00" in text:
        return {"kind": BINARY_KIND}
    said = {"kind": TEXT_KIND, "text": clip(text, text_limit)}
    if not complete:
        said["read_bytes"] = len(head)
    return said


#: DEV-1392 — a downloaded file printed (``op_print_file``): how many pages one answer shows, at what resolution, how
#: long each program may take, and the files it keeps to print (the last ones downloaded).
PRINT_PAGES = 4
PRINT_DPI = 100
PRINT_SECONDS = 90
PRINT_KEEP = 20
PRINT_UNKNOWN = "Súbor {name} karta nestiahla; stiahnuté sú: {names}."
PRINT_KIND = "Vytlačiť viem PDF a dokument (ODT, DOCX, ODS, XLSX); súbor {name} nie je ani jedno."
PRINT_FAILED = "Súbor {name} sa vytlačiť nedal: {why}"
#: The fonts a document asks for, where each kind names them.
DOCUMENT_FONTS = {
    "content.xml": r'svg:font-family="([^"]+)"',
    "styles.xml": r'svg:font-family="([^"]+)"',
    "word/fontTable.xml": r'<w:font w:name="([^"]+)"',
    "xl/styles.xml": r'<name val="([^"]+)"',
}


def _program(argv, what):
    """Run a program of the print; its output, or :class:`Refused` with why it failed."""
    try:
        done = subprocess.run(argv, capture_output=True, text=True, timeout=PRINT_SECONDS)
    except (OSError, subprocess.SubprocessError) as exc:
        raise Refused(PRINT_FAILED.format(name=what, why=type(exc).__name__)) from exc
    if done.returncode != 0:
        raise Refused(PRINT_FAILED.format(name=what, why=clip(done.stderr.strip() or f"kód {done.returncode}", 300)))
    return done.stdout


def document_fonts(path):
    """The fonts a document (a zip: ODT, ODS, DOCX, XLSX) asks for, in its order, without the quotes."""
    found = []
    try:
        with zipfile.ZipFile(path) as document:
            for member, pattern in DOCUMENT_FONTS.items():
                if member not in document.namelist():
                    continue
                text = document.read(member).decode("utf-8", "replace")
                for name in re.findall(pattern, text):
                    name = name.replace("&apos;", "").strip("'\" ")
                    if name and name not in found:
                        found.append(name)
    except (zipfile.BadZipFile, OSError, KeyError):
        return []
    return found


def pdf_fonts(listing):
    """``pdffonts`` as the agent reads it: each font's name (without a subset's prefix), its type, whether it is in
    the file and whether only a subset."""
    fonts = []
    for line in listing.splitlines()[2:]:
        parts = line.split()
        if len(parts) < 7:
            continue
        fonts.append(
            {
                "name": parts[0].split("+", 1)[-1],
                "type": " ".join(parts[1:-6]),
                "embedded": parts[-5] == "yes",
                "subset": parts[-4] == "yes",
            }
        )
    return fonts


def _ids_in(body, key):
    """The ids a JSON body names under *key* (a list or one), lower-case; ``[]`` for anything else."""
    try:
        data = json.loads(body or "")
    except (TypeError, ValueError):
        return []
    found = data.get(key) if isinstance(data, dict) else None
    found = found if isinstance(found, list) else [found] if found else []
    return [str(i).lower() for i in found]


def _only_language(body):
    """DEV-1299 — the body names a language and nothing else."""
    try:
        data = json.loads(body or "")
    except (TypeError, ValueError):
        return False
    return isinstance(data, dict) and list(data) == ["language"] and isinstance(data["language"], str)


def guard_allows(method, path, body, own):
    """May Tester's browser send this request to the customer's NEX Manager? (:data:`GUARD_REFUSED`) — *own* are the
    ids of its two accounts there, lower-case."""
    if method in READS:
        return True
    path = path.rstrip("/")
    if method == "POST" and (path in GUARD_OPEN_WRITES or path.startswith(GUARD_LAUNCH)):
        return True
    if method == "PUT" and path == OWN_LANGUAGE:
        return _only_language(body)
    parts = path.split("/")
    if parts[:3] != ["", "api", "v1"] or len(parts) not in (6, 7):
        return False
    where, key = (parts[3], parts[5]), {("groups", "members"): "user_ids", ("groups", "owners"): "user_ids"}
    key[("modules", "grants")] = "user_id"
    if where not in key:
        return False
    if method == "POST" and len(parts) == 6:
        named = _ids_in(body, key[where])
        return bool(named) and all(i in own for i in named)
    return method == "DELETE" and len(parts) == 7 and parts[6].lower() in own


class Worker:
    def __init__(self, open_context, config):
        self._open_context = open_context
        self.allowed = set(config["allowed"])
        self.text_limit = int(config["text_limit"])
        self.download_limit = int(config["download_limit"])
        self.engine = config["engine"]
        self.step_ms = int(config["step_ms"])
        self.accept_next_dialog = False
        self.hidden = set()
        #: DEV-1392 — the files the steps downloaded, by name, for ``op_print_file``.
        self.downloaded = {}
        self.events = {
            "failed_requests": [],
            "console_errors": [],
            "dialogs": [],
            "downloads": [],
            "new_tabs": [],
            "refused_writes": [],
            "language_changes": [],
        }
        guard = config.get("guard") or {}
        self.guarded = guard.get("host")
        self.own = {str(i).lower() for i in guard.get("own") or ()}
        self.windows = {}
        #: DEV-1379 — the windows of a phone with a finger (:meth:`op_window` ``touch``).
        self.touch_windows = set()
        self.window = FIRST_WINDOW
        self._facing = None
        self._open_window(FIRST_WINDOW)
        self._face()

    @property
    def context(self):
        return self.windows[self.window]

    def _open_window(self, name, locale=LOCALES[0], touch=False):
        context = self._open_context(locale, touch=True) if touch else self._open_context(locale)
        (self.touch_windows.add if touch else self.touch_windows.discard)(name)
        context.add_init_script(script=VISIBILITY_SCRIPT)
        if self.engine in FOLDER_ENGINES:
            context.add_init_script(script=FOLDER_SCRIPT)
        if self.guarded:
            context.route(lambda url: urlsplit(url).hostname == self.guarded, self._guard)
        context.on("request", self._request)
        self.windows[name] = context
        self.window = name
        self.page = context.new_page()
        self._watch(self.page)
        # After the first page on purpose: the event fires for every page, the first one included.
        context.on("page", self._new_page)

    def _guard(self, route, request):
        """DEV-1002 — a request to the customer's NEX Manager goes on only when :func:`guard_allows` it."""
        path = urlsplit(request.url).path
        try:
            body = request.post_data
        except (PlaywrightError, UnicodeDecodeError):
            body = None
        if guard_allows(request.method, path, body, self.own):
            route.continue_()
            return
        self._note("refused_writes", f"{request.method} {path}"[:200])
        refusal = {"code": GUARD_CODE, "message": GUARD_REFUSED, "detail": GUARD_REFUSED}
        route.fulfill(status=403, content_type="application/json", body=json.dumps(refusal, ensure_ascii=False))

    def _request(self, request):
        """DEV-1299 — a switch of Tester's own account's language, on any address: the backend switches it back after
        the card (the answer's ``language_changes``)."""
        address = urlsplit(request.url)
        if request.method == "PUT" and address.path.rstrip("/") == OWN_LANGUAGE:
            self._note("language_changes", address.hostname or "")

    # -- what happens on the page between steps ------------------------------------------------------------------
    def _note(self, kind, value):
        if len(self.events[kind]) < EVENTS_LIMIT:
            self.events[kind].append(value)

    def _watch(self, page):
        page.on("requestfailed", lambda r: self._note("failed_requests", f"{r.method} {r.url[:200]} — {r.failure}"))
        page.on("console", lambda m: self._note("console_errors", m.text[:500]) if m.type == "error" else None)
        page.on("pageerror", lambda e: self._note("console_errors", str(e)[:500]))
        page.on("dialog", self._dialog)
        page.on("download", lambda d: self._note("downloads", d))

    def _new_page(self, page):
        self._watch(page)
        self.page = page
        self._note("new_tabs", page.url[:200])

    def _dialog(self, dialog):
        self._note("dialogs", f"{dialog.type}: {dialog.message[:300]}")
        if self.accept_next_dialog:
            self.accept_next_dialog = False
            dialog.accept()
        else:
            dialog.dismiss()

    def _drain(self):
        found = {}
        for kind, items in self.events.items():
            if not items:
                continue
            if kind == "downloads":
                items = [self._download(d) for d in items]
            found[kind] = items
        self.events = {kind: [] for kind in self.events}
        return found

    def _download(self, download):
        """The file a step downloaded: its name, size and address, and what is in it (:func:`file_said`)."""
        said = {"file": download.suggested_filename, "bytes": None, "url": download.url[:200]}
        try:
            path = download.path()
            said["bytes"] = os.path.getsize(path)
            self.downloaded.pop(said["file"], None)
            self.downloaded[said["file"]] = path
            while len(self.downloaded) > PRINT_KEEP:
                self.downloaded.pop(next(iter(self.downloaded)))
            with open(path, "rb") as file:
                head = file.read(self.download_limit)
        except (PlaywrightError, OSError, TypeError):
            return said
        said.update(file_said(head, said["bytes"], self.text_limit))
        return said

    def _face(self):
        """Make the page the steps go to the one visible page: the page faced before is hidden, this one shown."""
        page = self.page
        if self._facing is page:
            return
        if self._facing is not None:
            self._show(self._facing, False)
        self._show(page, True)
        self._facing = page

    @staticmethod
    def _show(page, visible):
        try:
            if not page.is_closed():
                page.evaluate(SHOW, visible)
        except PlaywrightError:
            pass

    def _settle(self):
        try:
            self.page.wait_for_load_state("networkidle", timeout=SETTLE_MS)
        except PlaywrightError:
            pass

    def state(self, with_tree):
        self._face()  # a link may have opened a new tab: the browser goes to it and the tab left behind is hidden
        page = self.page
        pages = self.context.pages
        answer = {"url": page.url, "tabs": [p.url[:200] for p in pages], "window": self.window}
        if len(self.windows) > 1:
            answer["windows"] = list(self.windows)
        answer["tab"] = pages.index(page) if page in pages else 0
        try:
            answer["title"] = page.title()
            if with_tree:
                answer["tree"] = clip(page.locator("body").aria_snapshot(timeout=SETTLE_MS), self.text_limit)
        except PlaywrightError as exc:
            answer["tree_error"] = str(exc)[:300]
        answer.update(self._drain())
        return answer

    def _locator(self, selector):
        if not isinstance(selector, str) or not selector.strip():
            raise Refused("Krok potrebuje selektor — napríklad role=button[name='Uložiť'] alebo label=Heslo.")
        # Playwright's locator() has no engine for a field's label or placeholder — its own words for them are methods.
        for prefix, find in (("label=", self.page.get_by_label), ("placeholder=", self.page.get_by_placeholder)):
            if selector.startswith(prefix):
                return find(selector[len(prefix) :].strip().strip("'\""))
        return self.page.locator(selector)

    # -- the steps ---------------------------------------------------------------------------------------------
    def op_open(self, url):
        parts = urlsplit(str(url))
        if parts.scheme not in ("https", "http") or parts.hostname not in self.allowed:
            raise Refused(f"Adresu {url} prehliadač Testera neotvorí; smie len {', '.join(sorted(self.allowed))}.")
        self.page.goto(str(url), wait_until="load")
        self._settle()

    def op_click(self, selector=None):
        self._locator(selector).click()
        self._settle()

    def op_fill(self, selector=None, value=""):
        target = self._locator(selector)
        if len(str(value)) >= HIDDEN_MIN_LENGTH and target.evaluate("e => e.type === 'password'"):
            self.hidden.add(str(value))
        target.fill(str(value))

    def op_fill_password(self, selector=None, value=""):
        # DEV-1381 — the password of one of Tester's accounts, which the agent never sees: only into a field that
        # hides what is typed, so no read or screenshot of the page can show it.
        target = self._locator(selector)
        if not target.evaluate("e => e.type === 'password'"):
            raise Refused(PASSWORD_FIELD_ONLY)
        self.hidden.add(str(value))
        target.fill(str(value))

    def op_tap(self, selector=None):
        # DEV-1379 — a finger's tap, not a click: only in a window of a phone.
        if self.window not in self.touch_windows:
            raise Refused(TAP_REFUSED)
        self._locator(selector).tap()
        self._settle()

    def op_press(self, key, selector=None):
        if selector:
            self._locator(selector).press(str(key))
        else:
            self.page.keyboard.press(str(key))
        self._settle()

    def op_select(self, selector=None, value=""):
        self._locator(selector).select_option(str(value))
        self._settle()

    def op_check(self, selector=None, checked=True):
        self._locator(selector).set_checked(bool(checked))
        self._settle()

    def op_hover(self, selector=None):
        self._locator(selector).hover()

    def op_read(self, selector=None):
        target = self._locator(selector) if selector else self.page.locator("body")
        return {"text": clip(target.inner_text(), self.text_limit)}

    def op_viewport(self, width, height=900):
        width, height = int(width), int(height)
        if not (WIDTH_RANGE[0] <= width <= WIDTH_RANGE[1] and HEIGHT_RANGE[0] <= height <= HEIGHT_RANGE[1]):
            raise Refused(f"Okno {width}×{height} px nie je v rozsahu šírky {WIDTH_RANGE} a výšky {HEIGHT_RANGE}.")
        self.page.set_viewport_size({"width": width, "height": height})
        return {"viewport": {"width": width, "height": height}}

    def op_window_place(self, left=None, top=None, width=None, height=None):
        """DEV-1132 — move the window of the page on the screen and change its size, as a person drags it; where it is
        then, as the page sees it. A size alone keeps the other side of the page."""
        if self.engine not in PLACE_ENGINES:
            raise Refused(PLACE_REFUSED)
        asked = {
            "left": (left, LEFT_RANGE),
            "top": (top, TOP_RANGE),
            "width": (width, WIDTH_RANGE),
            "height": (height, HEIGHT_RANGE),
        }
        bounds = {}
        for side, (value, (low, high)) in asked.items():
            if value is None:
                continue
            try:
                number = None if isinstance(value, bool) else int(value)
            except (TypeError, ValueError):
                number = None
            if number is None or not low <= number <= high:
                raise Refused(f"{side} je celé číslo v px od {low} do {high}.")
            bounds[side] = number
        if not bounds:
            raise Refused("Povedz polohu okna (left, top), jeho veľkosť (width, height) alebo oboje.")
        session = self.context.new_cdp_session(self.page)
        try:
            window = session.send("Browser.getWindowForTarget")["windowId"]
            # A window the page put to full screen takes new bounds only once it is a normal window again.
            session.send("Browser.setWindowBounds", {"windowId": window, "bounds": {"windowState": "normal"}})
            session.send("Browser.setWindowBounds", {"windowId": window, "bounds": bounds})
        finally:
            session.detach()
        if "width" in bounds or "height" in bounds:
            size = self.page.viewport_size or {}
            width = bounds.get("width", size.get("width"))
            self.page.set_viewport_size({"width": width, "height": bounds.get("height", size.get("height"))})
        return {"placed": self.page.evaluate(WINDOW_SEEN)}

    def op_clipboard(self):
        """DEV-1132 — the text in the clipboard: what the app copied (a button „Kopírovať“)."""
        if not ENGINE_PERMISSIONS.get(self.engine):
            raise Refused(CLIPBOARD_REFUSED)
        return {"clipboard": clip(str(self.page.evaluate(CLIPBOARD) or ""), self.text_limit)}

    def op_theme(self, scheme):
        """The system's light or dark preference (``prefers-color-scheme``). An app with its own switch — the NEX apps
        keep the choice themselves; measured 28.12.2026 on NEX Inbox, which stayed dark — is switched by clicking it."""
        if scheme not in ("light", "dark"):
            raise Refused("Téma je light alebo dark.")
        self.page.emulate_media(color_scheme=scheme)
        return {"theme": scheme}

    def op_screenshot(self, selector=None, full_page=False):
        if selector:
            png = self._locator(selector).screenshot(type="png")
        else:
            png = self.page.screenshot(type="png", full_page=bool(full_page))
        return {"png": base64.b64encode(png).decode("ascii")}

    def op_print_file(self, name=None, first=1):
        """DEV-1392 — a file a step downloaded, as a printer prints it: a document is first printed to PDF by
        LibreOffice, as a person prints it; then the fonts it asks for, the fonts of the print (in the file or not) and
        up to :data:`PRINT_PAGES` pages from ``first`` as pictures."""
        name = str(name or "")
        path = self.downloaded.get(name)
        if path is None:
            raise Refused(PRINT_UNKNOWN.format(name=name or "bez mena", names=", ".join(self.downloaded) or "nič"))
        work = tempfile.mkdtemp(prefix="print-")
        try:
            with open(path, "rb") as file:
                head = file.read(8)
            asked = []
            if head.startswith(b"%PDF"):
                pdf = path
            elif head.startswith(b"PK"):
                asked = document_fonts(path)
                copy = os.path.join(work, os.path.basename(name.replace("\\", "/")) or "dokument")
                shutil.copyfile(path, copy)
                profile = "file://" + os.path.join(work, "profil")
                argv = ["soffice", f"-env:UserInstallation={profile}", "--headless", "--norestore"]
                _program([*argv, "--convert-to", "pdf", "--outdir", os.path.join(work, "pdf"), copy], name)
                printed = glob.glob(os.path.join(work, "pdf", "*.pdf"))
                if not printed:
                    raise Refused(PRINT_FAILED.format(name=name, why="LibreOffice nevytvoril PDF"))
                pdf = printed[0]
            else:
                raise Refused(PRINT_KIND.format(name=name))
            pages = int(re.search(r"^Pages:\s+(\d+)", _program(["pdfinfo", pdf], name), re.M).group(1))
            first = min(max(int(first or 1), 1), max(pages, 1))
            last = min(pages, first + PRINT_PAGES - 1)
            prefix = os.path.join(work, "strana")
            _program(["pdftoppm", "-png", "-r", str(PRINT_DPI), "-f", str(first), "-l", str(last), pdf, prefix], name)
            pictures = []
            for picture in sorted(glob.glob(prefix + "*.png")):
                with open(picture, "rb") as png:
                    pictures.append(base64.b64encode(png.read()).decode("ascii"))
            return {
                "print": {
                    "file": name,
                    "pages": pages,
                    "first": first,
                    "last": last,
                    "asked_fonts": asked,
                    "fonts": pdf_fonts(_program(["pdffonts", pdf], name)),
                },
                "pngs": pictures,
            }
        except (AttributeError, ValueError) as exc:
            raise Refused(PRINT_FAILED.format(name=name, why="nepoznám počet strán")) from exc
        finally:
            shutil.rmtree(work, ignore_errors=True)

    def op_evaluate(self, expression):
        result = self.page.evaluate(str(expression))
        return {"result": clip(json.dumps(result, ensure_ascii=False, default=str), self.text_limit)}

    def op_wait(self, ms=None, selector=None, state="visible"):
        if selector:
            self._locator(selector).wait_for(state=str(state))
        else:
            self.page.wait_for_timeout(min(max(int(ms or 0), 0), WAIT_LIMIT_MS))

    def op_back(self):
        self.page.go_back(wait_until="load")
        self._settle()

    def op_reload(self):
        self.page.reload(wait_until="load")
        self._settle()

    def op_tab(self, index):
        pages = self.context.pages
        index = int(index)
        if not 0 <= index < len(pages):
            raise Refused(f"Karta {index} neexistuje; otvorených je {len(pages)}.")
        self.page = pages[index]
        self.page.bring_to_front()
        self._face()

    def op_window(self, name, fresh=False, locale=None, touch=False):
        """Go to the window ``name``. ``fresh`` opens it anew — a window of its own, closing one of that name first, so
        an account signs in where nobody is signed in yet — in the browser language ``locale``, and DEV-1379 with
        ``touch`` as a phone with a finger; without it the window must be open already."""
        if touch and (not fresh or self.engine not in TOUCH_ENGINES):
            raise Refused(TOUCH_REFUSED if fresh else "Dotykové okno sa otvára len nanovo (fresh).")
        name = str(name or "").strip()
        if not name or len(name) > 60:
            raise Refused("Okno potrebuje meno.")
        locale = locale or LOCALES[0]
        if locale not in LOCALES:
            raise Refused(f"Jazyk prehliadača je jeden z {', '.join(LOCALES)}.")
        if fresh:
            if name in self.windows:
                self.windows.pop(name).close()
            elif len(self.windows) >= WINDOWS_LIMIT:
                raise Refused(f"Viac ako {WINDOWS_LIMIT} okien karta neotvorí.")
            self._open_window(name, locale, touch=bool(touch))
            self._face()
            return
        if name not in self.windows:
            raise Refused(f"Okno {name} nie je otvorené; otvorené sú {', '.join(self.windows)}.")
        self.window = name
        pages = self.context.pages
        self.page = pages[-1] if pages else self.context.new_page()
        self.page.bring_to_front()
        self._face()

    def op_upload(self, selector=None, name="", data=""):
        """Put a file of the version's test set into a file field — the backend sends its bytes; the name is only a
        name (a wrong base64 is a ValueError, said to the agent)."""
        base = os.path.basename(str(name).replace("\\", "/"))
        if not base or base in (".", ".."):
            raise Refused("Súbor potrebuje meno.")
        os.makedirs(UPLOAD_DIR, exist_ok=True)
        path = os.path.join(UPLOAD_DIR, base)
        with open(path, "wb") as out:
            out.write(base64.b64decode(str(data), validate=True))
        self._locator(selector).set_input_files(path)
        self._settle()

    def op_folder(self, folder=None, path=None, text=None):
        """DEV-1070 — what the app wrote to the test folders it picked; with ``text``, a text file written there first
        (a file a card needs beforehand, such as one that must not be overwritten)."""
        if urlsplit(self.page.url).scheme not in ("https", "http"):
            raise Refused("Skúšobný priečinok patrí aplikácii — najprv ju otvor.")
        if text is not None:
            parts = [p for p in str(path or "").replace("\\", "/").split("/") if p]
            if not parts or str(path).startswith(("/", "\\")) or any(p in (".", "..") for p in parts):
                raise Refused("Cesta k súboru je v skúšobnom priečinku, napríklad zapisky/swarm.md — bez „..“.")
            if not self.page.evaluate(FOLDER_WRITE, [FOLDER_ROOT, str(folder or ""), parts, str(text)]):
                raise Refused(f"Skúšobný priečinok „{folder}“ aplikácia ešte nevybrala — najprv ho vyber v aplikácii.")
        found = self.page.evaluate(FOLDER_READ, [FOLDER_ROOT, self.download_limit])
        said, budget = [], self.text_limit
        for entry in found[:EVENTS_LIMIT]:
            if "bytes" not in entry:
                said.append({"path": entry["path"]})
                continue
            item = {"path": entry["path"], "bytes": entry["bytes"]}
            item.update(file_said(base64.b64decode(entry["head"]), entry["bytes"], max(budget, 0)))
            budget -= len(item.get("text") or "")
            said.append(item)
        return {"folder": said}

    def op_api(self, method, url, key=None, body=None):
        """DEV-1074 — call the tried app's interface through the fence with the key the backend gives; the agent never
        has the key (the backend hides it in every answer) and the request goes to the app's own addresses only — never
        to the customer's NEX Manager the run leaves as it was. A redirect is answered as it is, not followed."""
        parts = urlsplit(str(url))
        if (
            parts.scheme not in ("https", "http")
            or parts.hostname not in self.allowed
            or parts.hostname == self.guarded
        ):
            raise Refused("Rozhranie volám len na adrese skúšanej aplikácie.")
        headers = {API_KEY_HEADER: str(key)} if key else {}
        if body is not None:
            headers["Content-Type"] = "application/json"
        response = self.context.request.fetch(
            str(url), method=str(method), headers=headers, data=body, max_redirects=0, timeout=self.step_ms
        )
        return {
            "api": {
                "status": response.status,
                "type": response.headers.get("content-type", ""),
                "body": clip(response.text(), self.text_limit),
            }
        }

    def op_dialog(self, accept=True):
        self.accept_next_dialog = bool(accept)
        return {"accept_next_dialog": self.accept_next_dialog}

    def op_fence_check(self, urls):
        """Which of *urls* this container reaches — the backend asks for addresses the fence must keep out."""
        reached, blocked = [], []
        for url in urls:
            try:
                response = self.context.request.get(str(url), timeout=4000, max_redirects=0)
                reached.append({"url": url, "status": response.status})
            except PlaywrightError:
                blocked.append(url)
        return {"reached": reached, "blocked": blocked}


#: The steps the browser knows — the whole protocol, by the name a step carries.
OPERATIONS = {
    "open": Worker.op_open,
    "click": Worker.op_click,
    "fill": Worker.op_fill,
    "fill_password": Worker.op_fill_password,
    "tap": Worker.op_tap,
    "print_file": Worker.op_print_file,
    "press": Worker.op_press,
    "select": Worker.op_select,
    "check": Worker.op_check,
    "hover": Worker.op_hover,
    "read": Worker.op_read,
    "viewport": Worker.op_viewport,
    "window_place": Worker.op_window_place,
    "clipboard": Worker.op_clipboard,
    "theme": Worker.op_theme,
    "screenshot": Worker.op_screenshot,
    "evaluate": Worker.op_evaluate,
    "wait": Worker.op_wait,
    "back": Worker.op_back,
    "reload": Worker.op_reload,
    "tab": Worker.op_tab,
    "window": Worker.op_window,
    "dialog": Worker.op_dialog,
    "upload": Worker.op_upload,
    "folder": Worker.op_folder,
    "api": Worker.op_api,
    "fence_check": Worker.op_fence_check,
}


def main():
    config = json.loads(sys.argv[1])
    with sync_playwright() as pw:
        if config["engine"] not in ENGINE_ARGS:
            say({"ok": False, "error": f"Prehliadač {config['engine']} Tester nemá."})
            return
        browser = getattr(pw, config["engine"]).launch(args=ENGINE_ARGS[config["engine"]])

        def open_context(locale, touch=False):
            phone = {"has_touch": True, "is_mobile": True} if touch else {}
            context = browser.new_context(
                ignore_https_errors=True,
                service_workers="block",
                accept_downloads=True,
                viewport=TOUCH_VIEWPORT if touch else {"width": int(config["width"]), "height": int(config["height"])},
                **phone,
                locale=locale,
                timezone_id="Europe/Bratislava",
                permissions=ENGINE_PERMISSIONS[config["engine"]],
            )
            # An action waits for its element only so long — a button that stays disabled is an answer, not a reason to
            # wait out the whole step; loading a page may take the whole step.
            context.set_default_timeout(int(config["action_ms"]))
            context.set_default_navigation_timeout(int(config["step_ms"]))
            return context

        worker = Worker(open_context, config)
        say({"ok": True, "ready": True, "browser": browser.version})
        for line in sys.stdin:
            if not line.strip():
                continue
            try:
                step = json.loads(line)
                op = str(step.pop("op", ""))
            except (ValueError, AttributeError):
                say({"ok": False, "error": "Krok nie je objekt JSON."})
                continue
            if op == "close":
                say({"ok": True, "closed": True})
                break
            handler = OPERATIONS.get(op)
            if handler is None:
                say({"ok": False, "error": f"Krok {op!r} prehliadač nepozná."})
                continue
            try:
                answer = {"ok": True, **(handler(worker, **step) or {})}
            except Refused as exc:
                answer = {"ok": False, "error": str(exc)}
            except (PlaywrightError, TypeError, ValueError) as exc:
                answer = {"ok": False, "error": clip(str(exc), 2000)}
            if op not in ("screenshot", "fence_check", "evaluate", "print_file"):
                answer.update(worker.state(with_tree=op in TREE_AFTER and answer["ok"]))
            say(masked(answer, worker.hidden))
        for context in worker.windows.values():
            context.close()
        browser.close()


if __name__ == "__main__":
    main()
