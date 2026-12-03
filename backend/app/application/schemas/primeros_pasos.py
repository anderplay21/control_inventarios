from datetime import datetime
from typing import Any, Dict, Literal, Optional
from pydantic import BaseModel, Field


class TourEstadoIn(BaseModel):
    estado: Literal["completado", "saltado", "en_curso"]
    paso: int = Field(0, ge=0)
    version: int = Field(1, ge=1)


class ProgresoPatchRequest(BaseModel):
    tour_id: Optional[str] = Field(None, max_length=80)
    tour: Optional[TourEstadoIn] = None
    hito_id: Optional[str] = Field(None, max_length=80)
    hito_valor: Optional[bool] = True
    checklist_oculto: Optional[bool] = None
    bienvenida_vista: Optional[bool] = None
    evento: Optional[
        Literal["tour_iniciado", "paso_visto", "tour_completado", "tour_saltado", "hito_completado"]
    ] = None
    paso_evento: Optional[int] = Field(None, ge=0)


class ProgresoResponse(BaseModel):
    tours: Dict[str, Any] = Field(default_factory=dict)
    hitos: Dict[str, bool] = Field(default_factory=dict)
    checklist_oculto: bool = False
    bienvenida_vista: bool = False
    actualizado_en: Optional[datetime] = None
    empresa_habilitado: bool = True


class ConfigEmpresaPatch(BaseModel):
    habilitado: Optional[bool] = None
    forzar_todos: Optional[bool] = None


class ConfigEmpresaResponse(BaseModel):
    habilitado: bool = True
    forzado_en: Optional[datetime] = None
