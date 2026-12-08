"""DEV-672 — the settings an app asks of each customer read by their name, in groups, each with one sentence.

08.12.2026 the Manažér entered twelve addresses of the NEX Genesis servers for NEX DualBook at MÁGERSTAV: the form
showed every field by its variable twice (GENESIS_URL_OFA above and below), one grey list without groups, explanation
or state —
NEX DualBook's ``.env.example`` marks them with a bare ``# @customer``. Director: „Je to neprehladné monotónne, prosím
spraviť živšie s fabami.“ On the proposal (groups with a name and the count filled in, a Slovak name and one sentence at
each field, the state in colour; the cockpit asks for a Slovak name at each setting of the customer): „Súhlasím, založ
tikety.“ — „Súhlasím, implementuj DEV-672 a DEV-673.“

The app says it in its ``.env.example``: ``# @group: „…“`` names the group of the settings below it (until the next
one),
``# @hint: „…“`` is the sentence of the setting right below it.
"""

from __future__ import annotations

from pathlib import Path

from backend.services import env_contract, failure_framing, orchestrator

GROUPED = (
    "# @group: „Servery NEX Genesis“\n"
    "# @customer required: „Adresa servera odberateľských faktúr“\n"
    "# @hint: „Napr. http://10.0.0.5:9105 — prázdne vypne načítanie faktúr.“\n"
    "GENESIS_URL_OFA=\n"
    "\n"
    "# @customer: „Časový limit volania v sekundách“\n"
    "GENESIS_TIMEOUT_SECONDS=30\n"
    "\n"
    "# @group: „Banka“\n"
    "# @customer-secret: „Heslo k WebDAV banky“\n"
    "BANK_WEBDAV_PASSWORD=\n"
)

#: NEX DualBook 0.3.0 as it is: bare markers, no group.
BARE = "# @customer\nGENESIS_URL_OFA=\n# @customer-secret\nBANK_WEBDAV_PASSWORD=\n"


def _by_key(text: str) -> dict[str, env_contract.Setting]:
    return {s.key: s for s in env_contract.parse(text).settings}


# --- reading the markers --------------------------------------------------------------------------------------------


def test_a_group_holds_the_settings_below_it_until_the_next_one_across_blank_lines():
    settings = _by_key(GROUPED)

    assert settings["GENESIS_URL_OFA"].group == "Servery NEX Genesis"
    assert settings["GENESIS_TIMEOUT_SECONDS"].group == "Servery NEX Genesis"
    assert settings["BANK_WEBDAV_PASSWORD"].group == "Banka"


def test_a_hint_is_the_sentence_of_the_setting_right_below_it():
    settings = _by_key(GROUPED)

    assert settings["GENESIS_URL_OFA"].hint == "Napr. http://10.0.0.5:9105 — prázdne vypne načítanie faktúr."
    assert settings["GENESIS_TIMEOUT_SECONDS"].hint == ""


def test_group_and_hint_are_no_settings_and_no_problems():
    contract = env_contract.parse(GROUPED)

    assert [s.key for s in contract.settings] == ["GENESIS_URL_OFA", "GENESIS_TIMEOUT_SECONDS", "BANK_WEBDAV_PASSWORD"]
    assert contract.problems == ()


def test_a_name_of_its_own_is_told_from_the_variable_put_in_its_place():
    settings = _by_key(GROUPED + "# @customer\nPLAIN=\n")

    assert settings["GENESIS_URL_OFA"].labelled is True
    assert settings["PLAIN"].labelled is False
    assert settings["PLAIN"].label == "PLAIN"


def test_a_group_without_a_name_and_a_hint_above_no_variable_are_said():
    problems = env_contract.parse("# @group\n# @customer: „A“\nA=\n\n# @hint: „Veta“\n").problems

    assert problems == (
        "značka @group na riadku 1 potrebuje názov skupiny, napr. „Servery NEX Genesis“",
        "značka na riadku 5 nestojí nad žiadnou premennou",
    )


# --- what the Manažér would read as a bare variable -----------------------------------------------------------------


def test_every_setting_without_a_name_or_a_group_is_named():
    contract = env_contract.parse(BARE)

    assert env_contract.unnamed_settings(contract) == [
        "GENESIS_URL_OFA nemá slovenský názov ani skupinu",
        "BANK_WEBDAV_PASSWORD nemá slovenský názov ani skupinu",
    ]
    assert env_contract.unnamed_settings(env_contract.parse(GROUPED)) == []


def test_a_named_setting_outside_any_group_lacks_only_the_group():
    contract = env_contract.parse("# @customer: „Adresa“\nA=\n# @group: „G“\n# @customer\nB=\n")

    assert env_contract.unnamed_settings(contract) == [
        "A nemá skupinu",
        "B nemá slovenský názov",
    ]


def test_settings_the_cockpit_writes_itself_need_no_name():
    contract = env_contract.parse("# @public-url\nPUBLIC_URL=\n# @app-url: nex-dualbook\nNEX_DUALBOOK_BASE_URL=\n")

    assert env_contract.unnamed_settings(contract) == []


# --- the standard enters the scope; the check before the start holds a project that took groups up ------------------


def _project(tmp_path: Path, example: str) -> Path:
    (tmp_path / ".env.example").write_text(example, encoding="utf-8")
    return tmp_path


def test_a_project_with_bare_markers_gets_the_standard_into_its_scope(tmp_path):
    missing = [s.key for s in orchestrator.missing_icc_standards(_project(tmp_path, BARE))]

    assert "nastavenia_zakaznika" in missing


def test_a_project_with_named_grouped_settings_lacks_no_such_standard(tmp_path):
    missing = [s.key for s in orchestrator.missing_icc_standards(_project(tmp_path, GROUPED))]

    assert "nastavenia_zakaznika" not in missing


def test_the_scope_sentence_names_both_markers():
    [standard] = [s for s in orchestrator.ICC_STANDARDS if s.key == "nastavenia_zakaznika"]

    assert "@group" in standard.scope_sentence and "@hint" in standard.scope_sentence


def test_the_check_before_the_start_holds_a_project_that_took_groups_up(tmp_path):
    half = GROUPED + "# @customer\nPLAIN=\n"

    said = orchestrator.customer_settings_check(_project(tmp_path, half))

    assert said == failure_framing.CUSTOMER_SETTINGS_UNNAMED + "PLAIN nemá slovenský názov."
    assert failure_framing.is_source_check(said)


def test_the_check_before_the_start_lets_a_project_without_groups_pass_its_scope_carries_it(tmp_path):
    assert orchestrator.customer_settings_check(_project(tmp_path, BARE)) is None
    assert orchestrator.customer_settings_check(_project(tmp_path, GROUPED)) is None
