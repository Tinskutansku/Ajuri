"""ajolistaversion syötteiden tiivisteet (ROADMAP S2)

Revision ID: c3f1a9e7d2b6
Revises: b5d8e1f2a3c4
Create Date: 2026-12-12 10:00:00.000000

Tanjan päätös issuessa #58 (vaihtoehto C): versioon tallennetaan
optimointisyötteiden tiivisteet, joilla tunnistetaan julkaistun ajolistan
vanhentuminen. NULL = versio on luotu ennen tätä, eikä sille näytetä
varoitusta.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'c3f1a9e7d2b6'
down_revision: Union[str, Sequence[str], None] = 'b5d8e1f2a3c4'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column('ajolista_versio', sa.Column('syote_tiivisteet', sa.JSON(), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column('ajolista_versio', 'syote_tiivisteet')
