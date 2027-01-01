"""DEV-1345 — a version graduated to 1.0.0 has the tag of its new number, at its graduation commit, in the project's
git and on GitHub, as a verified version has the tag of its number at its verified commit.

01.01.2027, the PROD page of NEX Legal Watch 1.0.0 at ICC s.r.o.: „Projekt nemá v gite značku verzie 1.0.0, na
ktorej inštalácia beží — NEX Studio Visual preto nevie porovnať jej nastavenie s tým, ako túto verziu zapisuje.“ The
version was graduated from 0.3.1 at its acceptance; git had ``v0.3.1`` and no ``v1.0.0``, and so had every graduated
version with its code on ANDROS — NEX DualBook, NEX HelpDesk, NEX Archive, NEX Finance. The settings of an installation
are compared with the version's by that tag (``uat_provisioner.project_compose_at``). Director: „Súhlasím, založ tikety
a oprav“.
"""

from __future__ import annotations

import pytest

from backend.services import deploy as deploy_service
from tests.test_DEV1336_graduation_moves_the_whole_version_folder import (  # noqa: F401 — deploy_log is a fixture
    _git,
    _graduated_at_acceptance,
    _graduated_the_old_way,
    deploy_log,
)


def _tagged(repo, tag: str = "v1.0.0") -> str:
    """The commit *tag* names in *repo* — ``""`` when it has no such tag."""
    names = _git(repo, "tag", "-l", tag)
    return _git(repo, "rev-parse", f"{tag}^{{commit}}") if names else ""


@pytest.mark.asyncio
async def test_the_graduation_at_the_acceptance_tags_its_commit_with_the_new_number(db_session, monkeypatch, tmp_path):
    _project, version, _customer, work, origin, _checked = await _graduated_at_acceptance(
        db_session, monkeypatch, tmp_path
    )

    assert version.graduation_commit
    assert _tagged(work) == version.graduation_commit, "the project's git names the graduated code by its number"
    assert _tagged(origin) == version.graduation_commit, "and GitHub does"


def test_a_graduated_version_without_its_tag_gets_it_once_after_a_start(
    db_session,
    monkeypatch,
    tmp_path,
    deploy_log,  # noqa: F811
):
    project, version, work, origin = _graduated_the_old_way(db_session, monkeypatch, tmp_path)
    assert _tagged(work) == ""

    assert deploy_service.tag_graduations(db_session) == [f"{project.slug} 1.0.0"]

    assert _tagged(work) == _tagged(origin) == version.graduation_commit

    # The next start finds the tag where it belongs: nothing made, nothing pushed, nothing said.
    deploy_log.clear()
    assert deploy_service.tag_graduations(db_session) == []
    assert not deploy_log.records, [r.getMessage() for r in deploy_log.records]


def test_a_tag_left_at_an_earlier_graduation_commit_follows_the_recorded_one(db_session, monkeypatch, tmp_path):
    """DEV-1336 completes a graduation with a commit of its own and records it as the graduation commit — the tag goes
    with it, locally and on GitHub."""
    project, version, work, origin = _graduated_the_old_way(db_session, monkeypatch, tmp_path)
    earlier = _git(work, "rev-parse", "HEAD~1")
    _git(work, "tag", "-a", "v1.0.0", earlier, "-m", "an earlier graduation commit")
    _git(work, "push", "-q", "origin", "refs/tags/v1.0.0")

    assert deploy_service.tag_graduations(db_session) == [f"{project.slug} 1.0.0"]

    assert _tagged(work) == _tagged(origin) == version.graduation_commit != earlier


def test_a_version_never_graduated_gets_no_tag_of_another_number(db_session, monkeypatch, tmp_path):
    project, version, work, origin = _graduated_the_old_way(db_session, monkeypatch, tmp_path)
    version.graduated_from = None
    db_session.flush()

    assert deploy_service.tag_graduations(db_session) == []
    assert _tagged(work) == _tagged(origin) == ""


@pytest.mark.asyncio
async def test_a_branch_github_refused_is_said_once_and_the_tag_waits_here_for_the_next_start(
    db_session, monkeypatch, tmp_path
):
    from backend.services import git_push
    from tests.test_a_graduation_commit_reaches_github import _first_prod_deploy

    pushed: list[tuple] = []
    real_push = git_push.push

    def _push(root, *args, **kwargs):
        pushed.append(args)
        return real_push(root, *args, **kwargs)

    monkeypatch.setattr(git_push, "push", _push)

    event, bumped, work, _origin = await _first_prod_deploy(
        db_session, monkeypatch, tmp_path, push_to=tmp_path / "missing.git"
    )

    assert bumped == "1.0.0"
    github = [w for w in event.warnings if "GitHub" in w]
    assert len(github) == 1 and "Značka" not in github[0], github
    assert _tagged(work) == _git(work, "rev-parse", "HEAD"), "the tag is made here all the same"
    assert pushed and not [a for a in pushed if "refs/tags/v1.0.0" in a], "a GitHub that refused was asked again"


def test_the_reason_of_git_is_its_fatal_line_not_the_advice_after_it():
    refused = (
        "fatal: '/srv/missing.git' does not appear to be a git repository\n"
        "fatal: Could not read from remote repository.\n\n"
        "Please make sure you have the correct access rights\nand the repository exists.\n"
    )

    assert deploy_service._git_reason(refused) == "fatal: '/srv/missing.git' does not appear to be a git repository"
    assert deploy_service._git_reason("error: src refspec v1.0.0 does not match any\n") == (
        "error: src refspec v1.0.0 does not match any"
    )
    assert deploy_service._git_reason("hint: one\nthe last line\n") == "the last line"
    assert deploy_service._git_reason("") == "git neuviedol dôvod"
