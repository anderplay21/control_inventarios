/**
 * Descarga de reportes en Excel o PDF (`formato=xlsx|pdf` de las rutas del
 * núcleo contable). Va aparte porque lo usan `nucleo.tsx` y `reportes.tsx`, y
 * `reportes.tsx` ya importa de `nucleo.tsx`.
 */
import React, { useState } from 'react'
import { Button, Stack } from '@mui/material'
import { PictureAsPdf, TableView } from '@mui/icons-material'
import toast from 'react-hot-toast'
import { apiClient } from '@/api/client'

const boton = { textTransform: 'none' as const }

export async function descargarReporte(url: string, params: Record<string, unknown>, formato: 'xlsx' | 'pdf') {
  try {
    const r = await apiClient.get(url, { params: { ...params, formato }, responseType: 'blob' })
    const disp = String(r.headers['content-disposition'] ?? '')
    const nombre = /filename="?([^"]+)"?/.exec(disp)?.[1] ?? `reporte.${formato}`
    const enlace = document.createElement('a')
    enlace.href = URL.createObjectURL(r.data)
    enlace.download = nombre
    enlace.click()
    URL.revokeObjectURL(enlace.href)
  } catch (e: any) {
    // El error llega como blob: se lee para mostrar el mensaje del servidor.
    let mensaje = 'No se pudo descargar el reporte'
    try { mensaje = JSON.parse(await e?.response?.data?.text())?.detail ?? mensaje } catch { /* sin detalle */ }
    toast.error(mensaje)
  }
}

/** Descarga cualquier respuesta binaria (GET o POST con `responseType: 'blob'`). */
export async function descargarArchivo(peticion: () => Promise<{ data: Blob; headers: Record<string, unknown> }>,
                                       porDefecto: string) {
  try {
    const r = await peticion()
    const disp = String(r.headers['content-disposition'] ?? '')
    const enlace = document.createElement('a')
    enlace.href = URL.createObjectURL(r.data)
    enlace.download = /filename="?([^"]+)"?/.exec(disp)?.[1] ?? porDefecto
    enlace.click()
    URL.revokeObjectURL(enlace.href)
  } catch (e: any) {
    let mensaje = 'No se pudo descargar el archivo'
    try { mensaje = JSON.parse(await e?.response?.data?.text())?.detail ?? mensaje } catch { /* sin detalle */ }
    toast.error(mensaje)
  }
}

export function BotonesExportar({ url, params, deshabilitado }: {
  url: string; params: Record<string, unknown>; deshabilitado?: boolean
}) {
  const [bajando, setBajando] = useState<string | null>(null)
  const bajar = async (formato: 'xlsx' | 'pdf') => {
    setBajando(formato)
    await descargarReporte(url, params, formato)
    setBajando(null)
  }
  return (
    <Stack direction="row" spacing={1}>
      <Button size="small" variant="outlined" startIcon={<TableView />} sx={boton}
              disabled={deshabilitado || !!bajando} onClick={() => bajar('xlsx')}>
        {bajando === 'xlsx' ? 'Generando…' : 'Excel'}</Button>
      <Button size="small" variant="outlined" startIcon={<PictureAsPdf />} sx={boton}
              disabled={deshabilitado || !!bajando} onClick={() => bajar('pdf')}>
        {bajando === 'pdf' ? 'Generando…' : 'PDF'}</Button>
    </Stack>
  )
}

