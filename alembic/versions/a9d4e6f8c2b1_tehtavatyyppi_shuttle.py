"""tehtavatyyppi: uusi arvo SHUTTLE (ROADMAP W2)

Revision ID: a9d4e6f8c2b1
Revises: f3a7c1e9b2d5
Create Date: 2026-12-29 03:00:00.000000

Tanjan päätös issuessa #84 (vaihtoehto A): shuttle-valmiusikkuna on
tehtävä tyypillä `shuttle`. Kanta tallentaa enumin nimen (SHUTTLE) kuten
muutkin tehtävätyypit.

SQLitessä enum on pelkkä VARCHAR ilman tarkistusta, joten muutos koskee
vain PostgreSQLiä.
"""
from typing import Sequence, Union

from alembic import op


# revision identifiers, used by Alembic.
revision: str = 'a9d4e6f8c2b1'
down_revision: Union[str, Sequence[str], None] = 'f3a7c1e9b2d5'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    if op.get_bind().dialect.name == 'postgresql':
        op.execute("ALTER TYPE tehtavatyyppi ADD VALUE IF NOT EXISTS 'SHUTTLE'")


def downgrade() -> None:
    """Downgrade schema.

    PostgreSQL ei osaa poistaa enum-arvoa, joten tyyppi luodaan uudelleen
    ilman sitä. Shuttle-tehtäviä ei voi muuntaa muuksi tyypiksi, joten
    paluu epäonnistuu selvällä virheellä, jos niitä on kannassa.
    """
    if op.get_bind().dialect.name != 'postgresql':
        return
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM tehtava WHERE tyyppi = 'SHUTTLE') THEN
                RAISE EXCEPTION 'Kannassa on shuttle-tehtäviä: poista ne ennen paluuta';
            END IF;
        END $$;
        """
    )
    op.execute("ALTER TYPE tehtavatyyppi RENAME TO tehtavatyyppi_vanha")
    op.execute("CREATE TYPE tehtavatyyppi AS ENUM ('HENKILO', 'SIIRTYMA', 'PALUU', 'TAVARA')")
    op.execute(
        "ALTER TABLE tehtava ALTER COLUMN tyyppi TYPE tehtavatyyppi "
        "USING tyyppi::text::tehtavatyyppi"
    )
    op.execute("DROP TYPE tehtavatyyppi_vanha")
