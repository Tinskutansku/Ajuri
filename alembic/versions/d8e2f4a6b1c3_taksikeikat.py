"""taksi-fallback: tehtava.taksilla, taksikeikka-taulu ja tuotannon taksihinnat (ROADMAP T2)

Revision ID: d8e2f4a6b1c3
Revises: c3f1a9e7d2b6
Create Date: 2026-12-13 03:00:00.000000

Tanjan päätös issuessa #59 (vaihtoehto A): merkintä tehtävään, TAKSI-rivit
omaan tauluun versiokohtaisesti, hinta-arvion parametrit tuotannolle
(NULL = arviota ei lasketa).
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'd8e2f4a6b1c3'
down_revision: Union[str, Sequence[str], None] = 'c3f1a9e7d2b6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # Olemassa olevat tehtävät: ei taksilla. server_default vain migraation
    # ajaksi kuten aiemmissa NOT NULL -lisäyksissä.
    op.add_column(
        'tehtava',
        sa.Column('taksilla', sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.alter_column('tehtava', 'taksilla', server_default=None)

    op.add_column('tuotanto', sa.Column('taksi_aloitus_eur', sa.Float(), nullable=True))
    op.add_column('tuotanto', sa.Column('taksi_eur_km', sa.Float(), nullable=True))
    op.add_column('tuotanto', sa.Column('taksi_eur_min', sa.Float(), nullable=True))

    op.create_table('taksikeikka',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('versio_id', sa.Integer(), nullable=False),
    sa.Column('tehtava_id', sa.Integer(), nullable=False),
    sa.Column('matka_km', sa.Float(), nullable=False),
    sa.Column('kesto_min', sa.Integer(), nullable=False),
    sa.Column('arvio_eur', sa.Float(), nullable=True),
    sa.ForeignKeyConstraint(['tehtava_id'], ['tehtava.id'], ),
    sa.ForeignKeyConstraint(['versio_id'], ['ajolista_versio.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('versio_id', 'tehtava_id')
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table('taksikeikka')
    op.drop_column('tuotanto', 'taksi_eur_min')
    op.drop_column('tuotanto', 'taksi_eur_km')
    op.drop_column('tuotanto', 'taksi_aloitus_eur')
    op.drop_column('tehtava', 'taksilla')
