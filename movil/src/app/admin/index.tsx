/**
 * Centro de Comando de TittanAdmin: estatus consolidado de la plataforma,
 * indicadores clave según permisos del operador, accesos rápidos al Copiloto IA
 * y a Telegram/WhatsApp, y última actividad de bitácora.
 */
import { useCallback, useEffect, useState } from 'react'
import { Alert, Pressable, RefreshControl, ScrollView, View } from 'react-native'
import { router } from 'expo-router'
import { useSafeAreaInsets } from 'react-native-safe-area-context'
import * as Haptics from 'expo-haptics'
import {
  AlertTriangle, Building2, CheckCircle2, FolderKanban, LifeBuoy, LogOut,
  Moon, Send, ShieldCheck, Sparkles, Sun, Wallet,
} from 'lucide-react-native'
import {
  Acceso, Aparecer, Chip, ESPACIO, Fila, FondoMarca, RADIO, Seccion, Tarjeta, Texto, useTema,
} from '@/diseno'
import { useSesionAdmin } from '@/datos/adminSesion'
import { VERSION_APP } from '@/datos/config'

interface PreviewData {
  resumen: {
    fecha_hora?: string
    empresas?: { total: number; activas: number; suspendidas: number }
    soporte?: { abiertos: number; sin_responder: number; criticos: number }
    prospectos_nuevos?: { total: number }
    contabilidad?: {
      ingreso_recurrente?: string
      por_cobrar?: string
      empresas_en_mora?: number
    }
    fallos_7d?: { grupos_abiertos: number; ocurrencias: number }
    proyectos?: { total: number; incidencias_abiertas: number }
    mensajeria?: {
      canales_servidor?: { TELEGRAM: boolean; WHATSAPP: boolean }
      destinatarios_activos?: number
      automatizaciones_activas?: number
    }
    ultimas_acciones?: { fecha?: string; actor: string; accion: string; empresa?: string; detalle?: string }[]
  }
  texto: string
}

function fmtCop(val?: string | number) {
  const n = Number(String(val ?? 0).replace(/,/g, ''))
  if (Number.isNaN(n)) return String(val ?? '0')
  return '$' + Math.round(n).toLocaleString('es-CO')
}

export default function EstatusAdmin() {
  const { color, oscuro, setPreferencia } = useTema()
  const borde = useSafeAreaInsets()
  const { perfil, api, salir, puede } = useSesionAdmin()
  const [datos, setDatos] = useState<PreviewData | null>(null)
  const [cargando, setCargando] = useState(true)
  const [error, setError] = useState<string | null>(null)

  const cargar = useCallback(async (mostrarSpinner = false) => {
    if (mostrarSpinner) setCargando(true)
    try {
      const res = await api<PreviewData>('/plataforma/mensajeria/resumen-preview')
      setDatos(res)
      setError(null)
    } catch (e) {
      setError(e instanceof Error ? e.message : 'No se pudo cargar el estatus')
    } finally {
      setCargando(false)
    }
  }, [api])

  useEffect(() => {
    let vivo = true
    api<PreviewData>('/plataforma/mensajeria/resumen-preview')
      .then(res => { if (vivo) { setDatos(res); setError(null) } })
      .catch(e => { if (vivo) setError(e instanceof Error ? e.message : 'No se pudo cargar el estatus') })
      .finally(() => { if (vivo) setCargando(false) })
    return () => { vivo = false }
  }, [api])

  const confirmarSalida = () => {
    Alert.alert('Cerrar sesión', '¿Desea desvincular este teléfono de TittanAdmin?', [
      { text: 'Cancelar', style: 'cancel' },
      { text: 'Salir', style: 'destructive', onPress: () => salir() },
    ])
  }

  const r = datos?.resumen
  const tgOk = r?.mensajeria?.canales_servidor?.TELEGRAM
  const waOk = r?.mensajeria?.canales_servidor?.WHATSAPP

  return (
    <ScrollView
      style={{ flex: 1, backgroundColor: color.fondo }}
      contentContainerStyle={{ paddingBottom: ESPACIO.e8 }}
      refreshControl={<RefreshControl refreshing={cargando} onRefresh={() => cargar(true)} tintColor={color.acento} />}
    >
      {/* Cabecera ejecutiva */}
      <View style={{
        paddingTop: borde.top + ESPACIO.e4,
        paddingBottom: ESPACIO.e10,
        paddingHorizontal: ESPACIO.e5,
        gap: ESPACIO.e4,
      }}>
        <FondoMarca radio={32} />
        <View style={{ flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between' }}>
          <View style={{
            flexDirection: 'row', alignItems: 'center', gap: 6,
            paddingHorizontal: ESPACIO.e3, paddingVertical: 5, borderRadius: RADIO.total,
            backgroundColor: color.cristal, borderWidth: 1, borderColor: color.cristalBorde,
          }}>
            <ShieldCheck size={14} color={color.exitoSobreMarca} />
            <Texto variante="mini" style={{ color: color.sobreMarca }}>{perfil?.rol ?? 'OPERADOR'}</Texto>
          </View>

          <View style={{ flexDirection: 'row', gap: ESPACIO.e2 }}>
            <Pressable
              accessibilityLabel="Cambiar tema"
              onPress={() => {
                Haptics.selectionAsync()
                setPreferencia(oscuro ? 'claro' : 'oscuro')
              }}
              style={{
                width: 40, height: 40, borderRadius: RADIO.total, alignItems: 'center', justifyContent: 'center',
                backgroundColor: color.cristal, borderWidth: 1, borderColor: color.cristalBorde,
              }}
            >
              {oscuro ? <Sun size={18} color={color.sobreMarca} /> : <Moon size={18} color={color.sobreMarca} />}
            </Pressable>
            <Pressable
              accessibilityLabel="Cerrar sesión"
              onPress={confirmarSalida}
              style={{
                width: 40, height: 40, borderRadius: RADIO.total, alignItems: 'center', justifyContent: 'center',
                backgroundColor: color.cristal, borderWidth: 1, borderColor: color.cristalBorde,
              }}
            >
              <LogOut size={18} color={color.sobreMarca} />
            </Pressable>
          </View>
        </View>

        <View style={{ gap: 4 }}>
          <Texto variante="titulo" style={{ color: color.sobreMarca }}>
            Hola, {perfil?.nombre?.split(' ')[0] || perfil?.usuario}
          </Texto>
          <Texto variante="nota" style={{ color: color.sobreMarcaSuave }}>
            {perfil?.empresaNombre} · {r?.fecha_hora ? `Actualizado ${r.fecha_hora}` : `TittanAdmin ${VERSION_APP}`}
          </Texto>
        </View>

        <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: ESPACIO.e2 }}>
          <View style={{
            flexDirection: 'row', alignItems: 'center', gap: 6,
            paddingHorizontal: ESPACIO.e3, paddingVertical: 6, borderRadius: RADIO.total,
            backgroundColor: color.cristal,
          }}>
            <View style={{ width: 7, height: 7, borderRadius: 4, backgroundColor: tgOk ? color.exitoSobreMarca : color.alertaSobreMarca }} />
            <Texto variante="nota" style={{ color: color.sobreMarca }}>Telegram {tgOk ? 'activo' : 'inactivo'}</Texto>
          </View>
          <View style={{
            flexDirection: 'row', alignItems: 'center', gap: 6,
            paddingHorizontal: ESPACIO.e3, paddingVertical: 6, borderRadius: RADIO.total,
            backgroundColor: color.cristal,
          }}>
            <View style={{ width: 7, height: 7, borderRadius: 4, backgroundColor: waOk ? color.exitoSobreMarca : color.alertaSobreMarca }} />
            <Texto variante="nota" style={{ color: color.sobreMarca }}>WhatsApp {waOk ? 'activo' : 'inactivo'}</Texto>
          </View>
        </View>
      </View>

      {/* Tarjetas de acción principal */}
      <View style={{ marginTop: -ESPACIO.e6, paddingHorizontal: ESPACIO.e4, gap: ESPACIO.e5 }}>
        <Aparecer>
          <View style={{ flexDirection: 'row', gap: ESPACIO.e3 }}>
            <Acceso
              destacado
              icono={Sparkles}
              titulo="Copiloto IA"
              detalle="Consulte, opere o automatice con sus permisos"
              insignia="IA"
              onPress={() => router.push('/admin/chat')}
            />
            <Acceso
              icono={Send}
              titulo="Enviar estatus"
              detalle={`${r?.mensajeria?.automatizaciones_activas ?? 0} regla(s) activa(s)`}
              insignia="TG · WA"
              onPress={() => router.push('/admin/automatizaciones')}
            />
          </View>
        </Aparecer>

        {error && (
          <Tarjeta elevacion={1} relleno={ESPACIO.e4}>
            <Texto variante="nota" tono="peligro">{error}</Texto>
          </Tarjeta>
        )}

        {/* Indicadores ejecutivos */}
        <Aparecer orden={1}>
          <Seccion titulo="RESUMEN EN VIVO">
            <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: ESPACIO.e3 }}>
              {r?.empresas && (
                <Tarjeta elevacion={1} onPress={() => router.push('/admin/empresas')} style={{ width: '47.5%', gap: ESPACIO.e2 }}>
                  <View style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' }}>
                    <Building2 size={20} color={color.acento} />
                    <Chip texto={r.empresas.suspendidas ? `${r.empresas.suspendidas} susp.` : 'Al día'} tono={r.empresas.suspendidas ? 'alerta' : 'exito'} />
                  </View>
                  <Texto variante="cifra">{r.empresas.activas}</Texto>
                  <Texto variante="nota" tono="secundario">Empresas activas de {r.empresas.total}</Texto>
                </Tarjeta>
              )}

              {r?.soporte && (
                <Tarjeta elevacion={1} onPress={() => router.push('/admin/operacion')} style={{ width: '47.5%', gap: ESPACIO.e2 }}>
                  <View style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' }}>
                    <LifeBuoy size={20} color={r.soporte.criticos > 0 ? color.peligro : color.acento} />
                    <Chip texto={r.soporte.criticos > 0 ? `${r.soporte.criticos} críticos` : 'Estable'} tono={r.soporte.criticos > 0 ? 'peligro' : 'exito'} />
                  </View>
                  <Texto variante="cifra">{r.soporte.abiertos}</Texto>
                  <Texto variante="nota" tono="secundario">Tickets ({r.soporte.sin_responder} sin resp.)</Texto>
                </Tarjeta>
              )}

              {r?.contabilidad && (
                <Tarjeta elevacion={1} onPress={() => router.push('/admin/empresas')} style={{ width: '47.5%', gap: ESPACIO.e2 }}>
                  <View style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' }}>
                    <Wallet size={20} color={color.acento} />
                    <Chip texto={`${r.contabilidad.empresas_en_mora ?? 0} mora`} tono={(r.contabilidad.empresas_en_mora ?? 0) > 0 ? 'alerta' : 'exito'} />
                  </View>
                  <Texto variante="subtitulo" lineas={1}>{fmtCop(r.contabilidad.por_cobrar)}</Texto>
                  <Texto variante="nota" tono="secundario">Por cobrar · MRR {fmtCop(r.contabilidad.ingreso_recurrente)}</Texto>
                </Tarjeta>
              )}

              {r?.fallos_7d && (
                <Tarjeta elevacion={1} onPress={() => router.push('/admin/operacion')} style={{ width: '47.5%', gap: ESPACIO.e2 }}>
                  <View style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' }}>
                    <AlertTriangle size={20} color={r.fallos_7d.grupos_abiertos > 0 ? color.alerta : color.exito} />
                    <Chip texto="7 días" tono="neutro" punto={false} />
                  </View>
                  <Texto variante="cifra">{r.fallos_7d.grupos_abiertos}</Texto>
                  <Texto variante="nota" tono="secundario">Fallos UI ({r.fallos_7d.ocurrencias} eventos)</Texto>
                </Tarjeta>
              )}

              {r?.proyectos && (
                <Tarjeta elevacion={1} onPress={() => router.push('/admin/operacion')} style={{ width: '100%', gap: ESPACIO.e2 }}>
                  <View style={{ flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between' }}>
                    <View style={{ flexDirection: 'row', alignItems: 'center', gap: ESPACIO.e2 }}>
                      <FolderKanban size={20} color={color.acento} />
                      <Texto variante="cuerpoFuerte">Gestión de proyectos</Texto>
                    </View>
                    <Chip texto={`${r.proyectos.incidencias_abiertas} abiertas`} tono="acento" />
                  </View>
                  <Texto variante="nota" tono="secundario">
                    {r.proyectos.total} proyecto(s) activo(s) · {r.prospectos_nuevos?.total ?? 0} prospecto(s) nuevo(s) en landing
                  </Texto>
                </Tarjeta>
              )}
            </View>
          </Seccion>
        </Aparecer>

        {/* Últimas acciones de bitácora */}
        {puede('bitacora.ver') && (r?.ultimas_acciones?.length ?? 0) > 0 && (
          <Aparecer orden={2}>
            <Seccion titulo="ÚLTIMA ACTIVIDAD EN BITÁCORA">
              <Tarjeta elevacion={1} relleno={0}>
                {r!.ultimas_acciones!.map((a, i, arr) => (
                  <Fila
                    key={`${a.fecha}-${i}`}
                    icono={CheckCircle2}
                    colorIcono={color.acento}
                    titulo={`${a.accion}${a.empresa ? ` · ${a.empresa}` : ''}`}
                    detalle={`${a.actor} · ${a.detalle || a.fecha || ''}`}
                    ultima={i === arr.length - 1}
                  />
                ))}
              </Tarjeta>
            </Seccion>
          </Aparecer>
        )}
      </View>
    </ScrollView>
  )
}
