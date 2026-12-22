"""clase de asociación (Association Class) en relaciones_uml

Revision ID: 0003_clase_asoc
Revises: 0002_cascade
Create Date: 2026-12-18 00:00:00.000000

Agrega `relaciones_uml.clase_asociacion_id` (FK a clases_uml, ON DELETE
SET NULL) para representar la clase de asociación / tabla intermedia M:N
de UML 2.5.1 (§11.5) igual que Enterprise Architect: UNA asociación entre
las dos clases participantes y la clase intermedia unida a la relación
con una línea discontinua (antes se importaba como dos asociaciones).
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "0003_clase_asoc"
down_revision: Union[str, None] = "0002_cascade"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "relaciones_uml",
        sa.Column("clase_asociacion_id", sa.Integer(), nullable=True),
    )
    op.create_index(
        "ix_relaciones_uml_clase_asociacion_id",
        "relaciones_uml",
        ["clase_asociacion_id"],
    )
    op.create_foreign_key(
        "fk_relaciones_clase_asociacion",
        "relaciones_uml",
        "clases_uml",
        ["clase_asociacion_id"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint(
        "fk_relaciones_clase_asociacion", "relaciones_uml", type_="foreignkey"
    )
    op.drop_index(
        "ix_relaciones_uml_clase_asociacion_id", table_name="relaciones_uml"
    )
    op.drop_column("relaciones_uml", "clase_asociacion_id")
