/**
 * Ingreso: empresa (recordada del último ingreso), usuario y clave. Al entrar,
 * el servidor vincula este teléfono por 30 días.
 *
 * En TittanAdmin el ingreso es exclusivo para miembros de la consola del operador.
 */
import { useState } from 'react'
import { KeyboardAvoidingView, Platform, ScrollView, View } from 'react-native'
import { Redirect } from 'expo-router'
import { useSafeAreaInsets } from 'react-native-safe-area-context'
import { Building2, KeyRound, LogIn, ShieldCheck, UserRound } from 'lucide-react-native'
import { Aparecer, Boton, Campo, Chip, ESPACIO, FondoMarca, Tarjeta, Texto, useTema } from '@/diseno'
import { useSesion } from '@/datos/sesion'
import { useSesionAdmin } from '@/datos/adminSesion'
import { LogoTW } from '@/lite/marca'
import { ES_ADMIN, ES_LITE, NOMBRE_APP, RUTA_INICIO } from '@/datos/variante'
import { VERSION_APP } from '@/datos/config'

function VistaIngreso({
  autenticado, empresaRecordada, ingresar, aviso,
}: {
  autenticado: boolean
  empresaRecordada: string | null
  ingresar: (empresa: string, usuario: string, clave: string) => Promise<void>
  aviso: string | null
}) {
  const { color } = useTema()
  const borde = useSafeAreaInsets()
  const [empresa, setEmpresa] = useState(empresaRecordada ?? '')
  const [usuario, setUsuario] = useState('')
  const [clave, setClave] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [enviando, setEnviando] = useState(false)

  if (autenticado) return <Redirect href={RUTA_INICIO} />

  const listo = empresa.trim() && usuario.trim() && clave
  const enviar = async () => {
    if (!listo || enviando) return
    setEnviando(true)
    setError(null)
    try {
      await ingresar(empresa, usuario, clave)
    } catch (e) {
      setError(e instanceof Error ? e.message : 'No se pudo ingresar')
      setClave('')
    } finally {
      setEnviando(false)
    }
  }

  const subtituloMarca = ES_ADMIN
    ? 'Consola del operador · Acceso exclusivo'
    : ES_LITE
      ? 'Inspección de llantas en campo'
      : 'Mantenimiento en campo'

  return (
    <KeyboardAvoidingView style={{ flex: 1, backgroundColor: color.fondo }} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
      <ScrollView keyboardShouldPersistTaps="handled" bounces={false} contentContainerStyle={{ flexGrow: 1, paddingBottom: borde.bottom + ESPACIO.e6 }}>
        <View style={{ alignItems: 'center', gap: ESPACIO.e2, paddingTop: borde.top + ESPACIO.e10, paddingBottom: ESPACIO.e16 + ESPACIO.e2, paddingHorizontal: ESPACIO.e5 }}>
          <FondoMarca radio={36} />
          <Aparecer>
            <View style={{ padding: 6, borderRadius: 999, backgroundColor: color.cristal, borderWidth: 1, borderColor: color.cristalBorde }}>
              <LogoTW tamano={118} />
            </View>
          </Aparecer>
          <Aparecer orden={1} style={{ alignItems: 'center', gap: 6, marginTop: ESPACIO.e3 }}>
            <Texto variante="titulo" style={{ letterSpacing: 4, color: color.sobreMarca }}>{NOMBRE_APP.toUpperCase()}</Texto>
            <Texto style={{ textAlign: 'center', color: color.sobreMarcaSuave }}>{subtituloMarca}</Texto>
            {ES_ADMIN && (
              <View style={{
                flexDirection: 'row', alignItems: 'center', gap: 6, marginTop: 4,
                paddingHorizontal: ESPACIO.e3, paddingVertical: 5, borderRadius: 999,
                backgroundColor: color.cristal, borderWidth: 1, borderColor: color.cristalBorde,
              }}>
                <ShieldCheck size={14} color={color.exitoSobreMarca} />
                <Texto variante="mini" style={{ color: color.sobreMarca }}>ADMINISTRADOR.TITTANWARE.COM</Texto>
              </View>
            )}
          </Aparecer>
        </View>

        <Aparecer orden={2} style={{ marginTop: -ESPACIO.e12, paddingHorizontal: ESPACIO.e5 }}>
          <Tarjeta elevacion={3} relleno={ESPACIO.e5} style={{ gap: ESPACIO.e4 }}>
            <View style={{ gap: 2 }}>
              <View style={{ flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between' }}>
                <Texto variante="subtitulo">{ES_ADMIN ? 'Acceso de operador' : 'Bienvenido'}</Texto>
                {ES_ADMIN && <Chip texto="Solo equipo" tono="acento" punto={false} />}
              </View>
              <Texto variante="nota" tono="secundario">
                {ES_ADMIN
                  ? 'Ingrese con la empresa operadora y su usuario de la consola.'
                  : 'Ingrese con el usuario que le dio su empresa.'}
              </Texto>
            </View>
            {aviso && !error && <Texto variante="nota" tono="alerta">{aviso}</Texto>}
            <Campo
              etiqueta={ES_ADMIN ? 'Empresa operadora' : 'Código de la empresa'}
              valor={empresa} onCambio={setEmpresa} icono={Building2} sinMayusculas
              placeholder={ES_ADMIN ? 'código operador' : 'por ejemplo: demo'}
            />
            <Campo etiqueta="Usuario" valor={usuario} onCambio={setUsuario} icono={UserRound} sinMayusculas />
            <Campo etiqueta="Contraseña" valor={clave} onCambio={setClave} icono={KeyRound} secreto alEnviar={enviar} />
            {error && <Texto variante="nota" tono="peligro" accessibilityLiveRegion="polite">{error}</Texto>}
            <Boton titulo={ES_ADMIN ? 'Entrar a la consola' : 'Ingresar'} icono={LogIn} tamano="grande" ancho onPress={enviar} cargando={enviando} deshabilitado={!listo} />
          </Tarjeta>
        </Aparecer>

        <View style={{ flex: 1, justifyContent: 'flex-end', gap: ESPACIO.e2, paddingHorizontal: ESPACIO.e6, paddingTop: ESPACIO.e6 }}>
          <Texto variante="nota" tono="terciario" style={{ textAlign: 'center' }}>
            {ES_ADMIN
              ? 'Este teléfono quedará vinculado por 30 días a su rol de operador. Puede revocarlo en cualquier momento desde la consola web.'
              : 'Este teléfono quedará vinculado a su usuario. Su administrador puede retirarle el acceso desde el portal.'}
          </Texto>
          <Texto variante="mini" tono="terciario" style={{ textAlign: 'center' }}>{NOMBRE_APP} {VERSION_APP}</Texto>
        </View>
      </ScrollView>
    </KeyboardAvoidingView>
  )
}

function IngresoAdmin() {
  const { perfil, empresaRecordada, ingresar, aviso } = useSesionAdmin()
  return <VistaIngreso autenticado={!!perfil} empresaRecordada={empresaRecordada} ingresar={ingresar} aviso={aviso} />
}

function IngresoOperativo() {
  const { usuario, empresaRecordada, ingresar, aviso } = useSesion()
  return <VistaIngreso autenticado={!!usuario} empresaRecordada={empresaRecordada} ingresar={ingresar} aviso={aviso} />
}

export default function Ingreso() {
  return ES_ADMIN ? <IngresoAdmin /> : <IngresoOperativo />
}
