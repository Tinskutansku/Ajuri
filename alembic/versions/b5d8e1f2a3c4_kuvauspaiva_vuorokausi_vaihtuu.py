"""kuvauspaivan vuorokauden vaihto (yövuorot)

Revision ID: b5d8e1f2a3c4
Revises: e7b3a9c2d104
Create Date: 2026-12-08 09:00:00.000000

Tanjan päätös 8.12. (issue #53): kuvauspäivälle asetus "vuorokausi vaihtuu
klo X". Tyhjä = vanha käytös (päivä 00-24), joten olemassa olevat päivät
eivät muutu.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'b5d8e1f2a3c4'
down_revision: Union[str, Sequence[str], None] = 'e7b3a9c2d104'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column('kuvauspaiva', sa.Column('vuorokausi_vaihtuu', sa.Time(), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column('kuvauspaiva', 'vuorokausi_vaihtuu')
