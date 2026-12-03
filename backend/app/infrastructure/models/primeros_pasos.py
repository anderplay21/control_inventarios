from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Integer, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.sql import func

from app.core.database import Base


class PrimerosPasosProgreso(Base):
    __tablename__ = "primeros_pasos_progreso"

    id = Column(Integer, primary_key=True, index=True)
    usuario_id = Column(Integer, ForeignKey("usuarios.id", ondelete="CASCADE"), unique=True, nullable=False, index=True)
    tours = Column(JSONB, nullable=False, default=dict)
    hitos = Column(JSONB, nullable=False, default=dict)
    checklist_oculto = Column(Boolean, nullable=False, default=False)
    bienvenida_vista = Column(Boolean, nullable=False, default=False)
    actualizado_en = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class PrimerosPasosConfig(Base):
    __tablename__ = "primeros_pasos_config"

    id = Column(Integer, primary_key=True, default=1)
    habilitado = Column(Boolean, nullable=False, default=True)
    forzado_en = Column(DateTime(timezone=True), nullable=True)
    actualizado_en = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class PrimerosPasosEvento(Base):
    __tablename__ = "primeros_pasos_eventos"

    id = Column(Integer, primary_key=True, index=True)
    usuario_id = Column(Integer, ForeignKey("usuarios.id", ondelete="CASCADE"), nullable=False, index=True)
    evento = Column(String(40), nullable=False, index=True)
    tour_id = Column(String(80), nullable=True, index=True)
    paso = Column(Integer, nullable=True)
    hito_id = Column(String(80), nullable=True)
    creado_en = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
