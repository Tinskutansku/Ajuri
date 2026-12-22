"""paiva_kuski.ahdas_sallittu (ROADMAP V2)

Revision ID: f3a7c1e9b2d5
Revises: d8e2f4a6b1c3
Create Date: 2026-12-22 03:00:00.000000

Tanjan päätös issuessa #72 (vaihtoehto A, kohta 2A): koordinaattorin lupa
käyttää auton max-paikkoja tallennetaan päivän kuskiin.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'f3a7c1e9b2d5'
down_revision: Union[str, Sequence[str], None] = 'd8e2f4a6b1c3'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # Olemassa olevat rivit: ei lupaa. server_default vain migraation ajaksi
    # kuten aiemmissa NOT NULL -lisäyksissä.
    op.add_column(
        'paiva_kuski',
        sa.Column('ahdas_sallittu', sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.alter_column('paiva_kuski', 'ahdas_sallittu', server_default=None)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column('paiva_kuski', 'ahdas_sallittu')
