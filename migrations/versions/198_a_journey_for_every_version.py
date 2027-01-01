"""Every version has its journey of Sprievodca — one at most (DEV-1331).

**What happened.** The Sprievodca of the cockpit was a choice: from 29.11.2026 96 versions were founded and 6 went its
way, the last on 02.12.2026. The Director 01.01.2027: „…skúsme to riešiť tak, že sprievodca nebude alternatívna voľba
ale jediná cesta od založenia verzie až do PROD.“ From now on a version is founded with its journey
(``backend.services.journeys.ensure_for_version``); the journey ends with the version — in PROD, or cancelled with it.

**What it changes.**

* A version has one journey: where two journeys held one version, the one kept is open before cancelled, then the one
  that carries the talk with Projektant, then the oldest; the others let go of the version and are closed as cancelled.
* A version's journey cannot be cancelled: a kept journey of a version not in PROD, which its person had cancelled
  while the Sprievodca was a choice, is open again.
* ``ux_journeys_version`` — a unique index on ``journeys.version_id`` (where set).
* Every version not in PROD without a journey gets one — only those, as the Director approved („cesty doplniť len
  verziám, ktoré nie sú v PROD“). In PROD = the version or a newer version of its project was deployed to PROD
  successfully — the reading of the journey itself; an older version a newer one replaced in PROD can never get there.
  The journey belongs to the project's owner (``projects.created_by``); the project's first version gets the journey of
  a new project, every later one the journey of a change. A cancelled version is deleted with its rows, so every
  version left is not cancelled.

**Downgrade** drops the index. The journeys stay — they hold only links, and the older cockpit reads them as journeys
started by hand.

Revision ID: 198
Revises: 197
Create Date: 2027-01-01
"""

from typing import Sequence, Union

from alembic import op

revision: str = "198"
down_revision: Union[str, None] = "197"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

#: The version ``v`` is in PROD: it, or a newer version of its project, has a successful deploy to PROD.
_IN_PROD = """
    EXISTS (
        SELECT 1 FROM deploy_events e
        WHERE e.project_id = v.project_id
          AND e.environment = 'prod'
          AND e.event_type = 'deploy'
          AND e.status = 'ok'
          AND string_to_array(e.version_number, '.')::int[] >= string_to_array(v.version_number, '.')::int[]
    )
"""


def upgrade() -> None:
    # One journey per version: the others let go of it and are closed.
    op.execute(
        """
        WITH ranked AS (
            SELECT id, row_number() OVER (
                PARTITION BY version_id
                ORDER BY (cancelled_at IS NOT NULL), (idea_id IS NULL), created_at, id
            ) AS place
            FROM journeys
            WHERE version_id IS NOT NULL
        )
        UPDATE journeys j
        SET version_id = NULL, cancelled_at = COALESCE(j.cancelled_at, now())
        FROM ranked
        WHERE ranked.id = j.id AND ranked.place > 1
        """
    )
    # A version's journey cannot be cancelled — the journey of a version not in PROD is open again.
    op.execute(
        f"""
        UPDATE journeys j
        SET cancelled_at = NULL
        FROM versions v
        WHERE j.version_id = v.id
          AND j.cancelled_at IS NOT NULL
          AND j.finished_at IS NULL
          AND NOT {_IN_PROD}
        """
    )
    op.create_index(
        "ux_journeys_version",
        "journeys",
        ["version_id"],
        unique=True,
        postgresql_where="version_id IS NOT NULL",
    )
    op.execute(
        f"""
        INSERT INTO journeys (id, user_id, kind, project_id, version_id, created_at)
        SELECT
            gen_random_uuid(),
            p.created_by,
            CASE
                WHEN EXISTS (
                    SELECT 1 FROM versions o
                    WHERE o.project_id = v.project_id
                      AND (o.created_at < v.created_at OR (o.created_at = v.created_at AND o.id < v.id))
                ) THEN 'change_app'
                ELSE 'new_app'
            END,
            v.project_id,
            v.id,
            v.created_at
        FROM versions v
        JOIN projects p ON p.id = v.project_id
        WHERE NOT EXISTS (SELECT 1 FROM journeys j WHERE j.version_id = v.id)
          AND NOT {_IN_PROD}
        """
    )


def downgrade() -> None:
    op.drop_index("ux_journeys_version", table_name="journeys")
