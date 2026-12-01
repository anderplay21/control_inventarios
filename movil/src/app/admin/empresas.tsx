/**
 * Empresas y Contabilidad consolidada en TittanAdmin.
 *
 * Respeta permisos `empresas.ver`, `empresas.editar` y `contabilidad.ver`.
 */
import { useCallback, useEffect, useMemo, useState } from 'react'
import { Alert, Pressable, RefreshControl, ScrollView, View } from 'react-native'
import { useSafeAreaInsets } from 'react-native-safe-area-context'
import * as Haptics from 'expo-haptics'
import { Building2, PauseCircle, PlayCircle, Search, Users, Wallet } from 'lucide-react-native'
import {
  Aparecer, Boton, Campo, Chip, ESPACIO, FondoMarca, RADIO, Seccion, Tarjeta, Texto, useTema,
} from '@/diseno'
import { useSesionAdmin } from '@/datos/adminSesion'

interface EmpresaItem {
  id: number
  codigo: string
  nombre: string
  nit?: string | null
  activo: boolean
  es_operador: boolean
  usuarios: number
  usuarios_activos: number
}

interface ContabilidadResumen {
  facturado: string
  recaudado: string
  por_cobrar: string
  ingreso_recurrente: string
  empresas_en_mora: number
  clientes: { cliente_id: number; codigo: string; saldo: string; dias_mora: number }[]
}

function fmtCop(val?: string | number) {
  const n = Number(String(val ?? 0).replace(/,/g, ''))
  if (Number.isNaN(n)) return String(val ?? '0')
  return '$' + Math.round(n).toLocaleString('es-CO')
}

export default function EmpresasAdmin() {
  const { color } = useTema()
  const borde = useSafeAreaInsets()
  const { api, puede } = useSesionAdmin()
  const [empresas, setEmpresas] = useState<EmpresaItem[]>([])
  const [contab, setContab] = useState<ContabilidadResumen | null>(null)
  const [buscar, setBuscar] = useState('')
  const [filtro, setFiltro] = useState<'TODAS' | 'ACTIVAS' | 'SUSPENDIDAS' | 'MORA'>('TODAS')
  const [expandida, setExpandida] = useState<number | null>(null)
  const [cargando, setCargando] = useState(true)
  const [error, setError] = useState<string | null>(null)

  const cargar = useCallback(async (mostrarSpinner = false) => {
    if (mostrarSpinner) setCargando(true)
    try {
      const [emps, cont] = await Promise.all([
        puede('empresas.ver') ? api<EmpresaItem[]>('/plataforma/empresas') : Promise.resolve(null),
        puede('contabilidad.ver') ? api<ContabilidadResumen>('/plataforma/contabilidad') : Promise.resolve(null),
      ])
      if (emps) setEmpresas(emps)
      if (cont) setContab(cont)
      setError(null)
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Error cargando empresas')
    } finally {
      setCargando(false)
    }
  }, [api, puede])

  useEffect(() => {
    let vivo = true
    Promise.all([
      puede('empresas.ver') ? api<EmpresaItem[]>('/plataforma/empresas') : Promise.resolve(null),
      puede('contabilidad.ver') ? api<ContabilidadResumen>('/plataforma/contabilidad') : Promise.resolve(null),
    ])
      .then(([emps, cont]) => {
        if (!vivo) return
        if (emps) setEmpresas(emps)
        if (cont) setContab(cont)
        setError(null)
      })
      .catch(e => { if (vivo) setError(e instanceof Error ? e.message : 'Error cargando empresas') })
      .finally(() => { if (vivo) setCargando(false) })
    return () => { vivo = false }
  }, [api, puede])

  const mapaMora = useMemo(() => {
    const m = new Map<number, { saldo: string; dias: number }>()
    for (const c of contab?.clientes ?? []) {
      m.set(c.cliente_id, { saldo: c.saldo, dias: c.dias_mora })
    }
    return m
  }, [contab])

  const filtradas = useMemo(() => {
    const q = buscar.trim().toLowerCase()
    return empresas.filter(e => {
      if (filtro === 'ACTIVAS' && !e.activo) return false
      if (filtro === 'SUSPENDIDAS' && e.activo) return false
      if (filtro === 'MORA' && (mapaMora.get(e.id)?.dias ?? 0) <= 0) return false
      if (q && !`${e.nombre} ${e.codigo} ${e.nit ?? ''}`.toLowerCase().includes(q)) return false
      return true
    })
  }, [empresas, buscar, filtro, mapaMora])

  const cambiarEstado = (e: EmpresaItem) => {
    const verbo = e.activo ? 'Suspender' : 'Reactivar'
    Alert.alert(`${verbo} empresa`, `¿Confirma ${verbo.toLowerCase()} a ${e.nombre} (${e.codigo})?`, [
      { text: 'Cancelar', style: 'cancel' },
      {
        text: verbo,
        style: e.activo ? 'destructive' : 'default',
        onPress: async () => {
          try {
            await api(`/plataforma/empresas/${e.id}/estado`, { metodo: 'PUT', params: { activo: !e.activo } })
            Haptics.notificationAsync(Haptics.NotificationFeedbackType.Success)
            cargar()
          } catch (err) {
            Alert.alert('Error', err instanceof Error ? err.message : 'No se pudo actualizar')
          }
        },
      },
    ])
  }

  return (
    <ScrollView
      style={{ flex: 1, backgroundColor: color.fondo }}
      contentContainerStyle={{ paddingBottom: ESPACIO.e8 }}
      refreshControl={<RefreshControl refreshing={cargando} onRefresh={() => cargar(true)} tintColor={color.acento} />}
    >
      <View style={{ paddingTop: borde.top + ESPACIO.e4, paddingBottom: ESPACIO.e6, paddingHorizontal: ESPACIO.e5, gap: ESPACIO.e2 }}>
        <FondoMarca radio={28} />
        <Texto variante="titulo" style={{ color: color.sobreMarca }}>Empresas y Cartera</Texto>
        <Texto variante="nota" style={{ color: color.sobreMarcaSuave }}>
          {empresas.length} registradas · {empresas.filter(e => e.activo).length} activas
        </Texto>
      </View>

      <View style={{ paddingHorizontal: ESPACIO.e4, marginTop: ESPACIO.e4, gap: ESPACIO.e4 }}>
        {!puede('empresas.ver') && (
          <Tarjeta elevacion={1}>
            <Texto variante="nota" tono="secundario">Su rol en consola no tiene el permiso empresas.ver.</Texto>
          </Tarjeta>
        )}

        {contab && (
          <Aparecer>
            <Tarjeta elevacion={2} style={{ gap: ESPACIO.e3 }}>
              <View style={{ flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between' }}>
                <View style={{ flexDirection: 'row', alignItems: 'center', gap: ESPACIO.e2 }}>
                  <Wallet size={19} color={color.acento} />
                  <Texto variante="cuerpoFuerte">Contabilidad consolidada</Texto>
                </View>
                <Chip texto={`${contab.empresas_en_mora} en mora`} tono={contab.empresas_en_mora > 0 ? 'alerta' : 'exito'} />
              </View>
              <View style={{ flexDirection: 'row', justifyContent: 'space-between', gap: ESPACIO.e2 }}>
                <View style={{ flex: 1 }}>
                  <Texto variante="mini" tono="terciario">MRR</Texto>
                  <Texto variante="cuerpoFuerte">{fmtCop(contab.ingreso_recurrente)}</Texto>
                </View>
                <View style={{ flex: 1 }}>
                  <Texto variante="mini" tono="terciario">RECAUDADO</Texto>
                  <Texto variante="cuerpoFuerte" tono="exito">{fmtCop(contab.recaudado)}</Texto>
                </View>
                <View style={{ flex: 1 }}>
                  <Texto variante="mini" tono="terciario">POR COBRAR</Texto>
                  <Texto variante="cuerpoFuerte" tono="alerta">{fmtCop(contab.por_cobrar)}</Texto>
                </View>
              </View>
            </Tarjeta>
          </Aparecer>
        )}

        {puede('empresas.ver') && (
          <>
            <Campo etiqueta="Buscar empresa" valor={buscar} onCambio={setBuscar} icono={Search} placeholder="Nombre, código o NIT" />

            <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: ESPACIO.e2 }}>
              {(['TODAS', 'ACTIVAS', 'SUSPENDIDAS', 'MORA'] as const).map(f => {
                if (f === 'MORA' && !puede('contabilidad.ver')) return null
                const sel = filtro === f
                return (
                  <Pressable
                    key={f}
                    onPress={() => { Haptics.selectionAsync(); setFiltro(f) }}
                    style={{
                      paddingHorizontal: ESPACIO.e3, paddingVertical: 8, borderRadius: RADIO.total,
                      backgroundColor: sel ? color.acento : color.superficie,
                      borderWidth: 1, borderColor: sel ? color.acento : color.borde,
                    }}
                  >
                    <Texto variante="nota" style={{ color: sel ? color.textoSobreAcento : color.textoSecundario }}>
                      {f === 'TODAS' ? 'Todas' : f === 'ACTIVAS' ? 'Activas' : f === 'SUSPENDIDAS' ? 'Suspendidas' : 'En mora'}
                    </Texto>
                  </Pressable>
                )
              })}
            </View>

            {error && <Texto variante="nota" tono="peligro">{error}</Texto>}

            <Seccion titulo={`EMPRESAS (${filtradas.length})`}>
              <View style={{ gap: ESPACIO.e3 }}>
                {filtradas.map(e => {
                  const mora = mapaMora.get(e.id)
                  const abierta = expandida === e.id
                  return (
                    <Tarjeta key={e.id} elevacion={1} onPress={() => setExpandida(abierta ? null : e.id)} style={{ gap: ESPACIO.e2 }}>
                      <View style={{ flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: ESPACIO.e2 }}>
                        <View style={{ flexDirection: 'row', alignItems: 'center', gap: ESPACIO.e2, flex: 1 }}>
                          <Building2 size={18} color={color.acento} />
                          <View style={{ flex: 1 }}>
                            <Texto variante="cuerpoFuerte" lineas={1}>{e.nombre}</Texto>
                            <Texto variante="nota" tono="secundario">{e.codigo}{e.nit ? ` · NIT ${e.nit}` : ''}</Texto>
                          </View>
                        </View>
                        <Chip texto={e.activo ? 'Activa' : 'Suspendida'} tono={e.activo ? 'exito' : 'peligro'} />
                      </View>

                      <View style={{ flexDirection: 'row', alignItems: 'center', gap: ESPACIO.e3, flexWrap: 'wrap' }}>
                        <View style={{ flexDirection: 'row', alignItems: 'center', gap: 5 }}>
                          <Users size={14} color={color.textoTerciario} />
                          <Texto variante="nota" tono="secundario">{e.usuarios_activos}/{e.usuarios} usuarios</Texto>
                        </View>
                        {mora && mora.dias > 0 && (
                          <Chip texto={`Mora ${mora.dias}d · ${fmtCop(mora.saldo)}`} tono="alerta" />
                        )}
                      </View>

                      {abierta && puede('empresas.editar') && !e.es_operador && (
                        <View style={{ paddingTop: ESPACIO.e2 }}>
                          <Boton
                            titulo={e.activo ? 'Suspender acceso' : 'Reactivar empresa'}
                            variante={e.activo ? 'peligro' : 'primario'}
                            icono={e.activo ? PauseCircle : PlayCircle}
                            onPress={() => cambiarEstado(e)}
                          />
                        </View>
                      )}
                    </Tarjeta>
                  )
                })}
              </View>
            </Seccion>
          </>
        )}
      </View>
    </ScrollView>
  )
}
