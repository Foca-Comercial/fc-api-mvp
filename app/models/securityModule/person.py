from typing import TYPE_CHECKING

from sqlalchemy import BigInteger, Boolean, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.database import Base

if TYPE_CHECKING:
    from app.models.securityModule.user import User


class Person(Base):
    __tablename__ = "person"
    __table_args__ = (
        # Único entre los que lo tienen (PostgreSQL admite varios NULL)
        UniqueConstraint("document_number", name="uq_person_document_number"),
    )

    id_person: Mapped[int] = mapped_column(
        BigInteger, primary_key=True, autoincrement=True
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    last_name: Mapped[str] = mapped_column(String(100), nullable=False)
    # Número de documento (solo dígitos, sin tipo). Opcional: las personas creadas
    # antes no lo tienen. El domiciliario lo usa para su usuario ("us" + documento) y
    # su contraseña inicial.
    document_number: Mapped[str | None] = mapped_column(String(15), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(10), nullable=True)
    email: Mapped[str | None] = mapped_column(String(100), nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    # PNI
    users: Mapped[list["User"]] = relationship(back_populates="person")
