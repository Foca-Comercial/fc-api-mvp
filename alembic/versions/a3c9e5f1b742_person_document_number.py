"""Número de documento de la persona

Revision ID: a3c9e5f1b742
Revises: d4f6a8c2e917
Create Date: 2026-11-30 18:00:00

El domiciliario inicia sesión con usuario "us" + documento y su contraseña inicial
es el documento. Es opcional (las personas existentes no lo tienen) y único entre
las que lo tienen. Sin tipo de documento (decisión del negocio).
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "a3c9e5f1b742"
down_revision: str | Sequence[str] | None = "d4f6a8c2e917"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "person", sa.Column("document_number", sa.String(length=15), nullable=True)
    )
    op.create_unique_constraint(
        "uq_person_document_number", "person", ["document_number"]
    )


def downgrade() -> None:
    op.drop_constraint("uq_person_document_number", "person", type_="unique")
    op.drop_column("person", "document_number")
