#!/usr/bin/env node
/**
 * Prueba de humo automatizada (Playwright + Chromium en Docker `ci-auditor`).
 *
 * - Lee las rutas automáticamente desde `src/components/layout/WorkspacePanel.tsx` (`WORKSPACES`).
 * - Intercepta `/api/**` con respuestas simuladas (no necesita servidor real).
 * - Falla si hay `pageerror`, errores de React (`Minified React error` / `Maximum update depth`),
 *   `#root` vacío, falta de `<main>`, o franja entre cabecera y panel lateral (al cargar y tras 800 px de scroll).
 * - Opcionalmente (`VERIFICAR_CONTRASTE=1`) verifica contraste AA (>= 4.5:1 normal, >= 3:1 en >= 24 px).
 */
const fs = require('fs')
const path = require('path')
const http = require('http')
const { chromium } = require('playwright-core')

const ROOT_FRONTEND = process.env.FRONTEND_DIR || path.resolve(__dirname, '..')
const DIST_DIR = process.env.DIST_DIR || path.join(ROOT_FRONTEND, 'dist')
const SALIDA = process.env.SALIDA || path.join(__dirname, 'capturas_humo')
const MODOS = (process.env.MODOS || 'escenario').split(',').map(s => s.trim()).filter(Boolean)
const VERIFICAR_CONTRASTE = process.env.VERIFICAR_CONTRASTE === '1'
const CHROME = process.env.CHROME || '/usr/bin/chromium-browser'

/** Extrae { id, path } de WORKSPACES en WorkspacePanel.tsx sin duplicar listas a mano. */
function extraerRutasWorkspaces() {
  const archivo = path.join(ROOT_FRONTEND, 'src/components/layout/WorkspacePanel.tsx')
  const src = fs.readFileSync(archivo, 'utf8')
  const bloque = src.match(/export const WORKSPACES\s*=\s*\[([\s\S]*?)\n\]/)
  if (!bloque) throw new Error('No se encontró export const WORKSPACES en WorkspacePanel.tsx')

  const rutas = []
  const re = /id:\s*'([^']+)'[\s\S]*?path:\s*'([^']+)'/g
  let m
  while ((m = re.exec(bloque[1])) !== null) {
    rutas.push({ id: m[1], path: m[2] })
  }
  if (rutas.length === 0) throw new Error('WORKSPACES vacío en WorkspacePanel.tsx')
  // Pantallas profundas añadidas al humo (TMS Profundidad Fases 1-5)
  rutas.push({ id: 'tms_alertas', path: '/tms/alertas' })
  rutas.push({ id: 'tms_torre', path: '/tms/torre-control' })
  rutas.push({ id: 'tms_tracking', path: '/tms/tracking' })
  rutas.push({ id: 'tms_360_viaje', path: '/tms/viajes?viaje=1' })
  rutas.push({ id: 'tms_360_vehiculo', path: '/tms/vehiculos?vehiculo=1' })
  return rutas
}

const MIME = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'application/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.svg': 'image/svg+xml',
  '.png': 'image/png',
  '.jpg': 'image/jpeg',
  '.webp': 'image/webp',
  '.woff2': 'font/woff2',
  '.ico': 'image/x-icon',
}

/** Servidor SPA estático ligero sobre `dist/` (equivalente a `vite preview`, 0 dependencias extra). */
function iniciarServidorEstatico(dir) {
  return new Promise((resolve, reject) => {
    const server = http.createServer((req, res) => {
      const urlPath = (req.url || '/').split('?')[0]
      let filePath = path.join(dir, urlPath === '/' ? 'index.html' : urlPath)
      if (!fs.existsSync(filePath) || fs.statSync(filePath).isDirectory()) {
        filePath = path.join(dir, 'index.html')
      }
      const ext = path.extname(filePath).toLowerCase()
      res.writeHead(200, { 'Content-Type': MIME[ext] || 'application/octet-stream' })
      fs.createReadStream(filePath).pipe(res)
    })
    server.on('error', reject)
    server.listen(0, '127.0.0.1', () => {
      const addr = server.address()
      resolve({ server, baseUrl: `http://127.0.0.1:${addr.port}` })
    })
  })
}

const USUARIO_MOCK = {
  id: 1,
  username: 'admin_humo',
  email: 'admin@tittanware.local',
  nombre: 'Admin',
  apellido: 'Humo',
  rol: 'ADMINISTRADOR',
  activo: true,
  permisos: { asistente: true, usuarios: true, dashboard: true },
}

function respuestaApiMock(urlStr) {
  const u = new URL(urlStr)
  const p = u.pathname

  if (p.endsWith('/health')) return { status: 200, body: { status: 'ok' } }
  if (p.endsWith('/auth/me')) return { status: 200, body: USUARIO_MOCK }
  if (p.includes('/tms/torre/estado')) {
    return {
      status: 200,
      body: {
        actualizado_en: '2026-12-04T15:00:00Z',
        resumen: { total_en_curso: 0, criticos: 0, alerta: 0, normal: 0, alertas_abiertas: 0, alertas_criticas: 0 },
        viajes: [],
        alertas: [],
        carga_operadores: [],
        bitacora: [],
      },
    }
  }
  if (p.includes('/tms/torre/tipos-novedad')) return { status: 200, body: [] }
  if (p.includes('/tms/config/motivos-no-cumplimiento')) return { status: 200, body: [] }
  if (p.includes('/tms/alertas/bandeja')) {
    return { status: 200, body: { contadores: { NUEVA: 0, RECONOCIDA: 0, EN_GESTION: 0, CERRADA: 0, DESCARTADA: 0, SLA_VENCIDO: 0 }, items: [], total: 0 } }
  }
  if (p.includes('/tms/dashboard/modelo')) {
    return {
      status: 200,
      body: {
        periodo: '30d',
        desde: '2026-11-04T00:00:00Z',
        hasta: '2026-12-04T00:00:00Z',
        flota: { vehiculos_totales: 10, vehiculos_usados: 8, utilizacion_pct: 80 },
        periodo_anterior: { viajes: 10, otif_pct: 92, retrasados: 1, minutos_retraso: 30, costo_por_km: 2500, km_totales: 8000, alertas: 2, desvios: 0 },
        viajes: { columnas: ['dia', 'semana', 'mes', 'estado', 'cliente', 'ruta', 'origen', 'destino', 'tipo_servicio', 'vehiculo', 'conductor', 'zona', 'viajes', 'otif_eval', 'otif_ok', 'retrasados', 'minutos_retraso', 'km_carga', 'km_vacios', 'costo_total', 'ingreso_flete', 'desvios'], filas: [] },
        otif_causas: { columnas: ['mes', 'estado', 'cliente', 'ruta', 'zona', 'causa', 'casos'], filas: [] },
        alertas: { columnas: ['mes', 'tipo_alerta', 'estado_alerta', 'nivel', 'vehiculo', 'conductor', 'ruta', 'cliente', 'zona', 'alertas', 'min_reconocer_sum', 'reconocidas_cnt', 'min_cerrar_sum', 'cerradas_cnt'], filas: [] },
        viajes_lista: [],
      },
    }
  }
  if (p.includes('/tms/360/viaje/')) {
    return {
      status: 200,
      body: {
        entidad: 'viaje',
        id: 1,
        seccion: 'resumen',
        resumen: {
          id: 1,
          codigo: 'VJ-HUMO-001',
          estado: 'EN_TRANSITO',
          origen_ciudad: 'Funza',
          destino_ciudad: 'Barranquilla',
          distancia_km: 985,
          valor_flete: 4500000,
          alertas_abiertas: 0,
          otif: { on_time: true, in_full: true, motivo: null },
          vehiculo: { id: 1, placa: 'WLP-842' },
          conductor: { id: 1, nombre: 'Carlos Mendoza' },
        },
      },
    }
  }
  if (p.includes('/tms/360/vehiculo/')) {
    return {
      status: 200,
      body: {
        entidad: 'vehiculo',
        id: 1,
        seccion: 'resumen',
        resumen: {
          id: 1,
          placa: 'WLP-842',
          tipo_vehiculo: 'TRACTOCAMION',
          marca: 'Kenworth',
          modelo: 'T800',
          estado_operativo: 'DISPONIBLE',
          total_viajes: 12,
          viajes_activos: 1,
          km_totales: 11800,
          costo_por_km: 3200,
          alertas_abiertas: 0,
          activo_ga: null,
        },
      },
    }
  }
  if (p.includes('/primeros-pasos/progreso')) {
    return {
      status: 200,
      body: {
        tours: {},
        hitos: {},
        checklist_oculto: true,
        bienvenida_vista: true,
        empresa_habilitado: true,
      },
    }
  }
  if (p.includes('/primeros-pasos/config')) return { status: 200, body: { habilitado: true, forzado_en: null } }
  if (p.includes('/primeros-pasos/metricas')) {
    return {
      status: 200,
      body: {
        total_usuarios: 5,
        usuarios_bienvenida_vista: 4,
        usuarios_tour_general_completado: 3,
        porcentaje_completado: 60,
        abandonos: [],
        iniciados_por_tour: {},
        completados_por_tour: {},
      },
    }
  }
  if (p.includes('/alertas/no-leidas/count')) return { status: 200, body: { count: 0 } }
  if (p.includes('/alertas')) return { status: 200, body: [] }
  if (p.includes('/tittanbot/estado')) return { status: 200, body: { activo: false } }
  if (p.includes('/pos/turnos/actual') || p.includes('/pos/turnos/activo')) return { status: 200, body: null }
  if (p.includes('/empresas/publico') || p.includes('/clientes/publico')) return { status: 200, body: [] }

  // Para endpoints de tableros/detalles complejos sin mock específico, devolvemos
  // 404 controlado para que TanStack Query muestre el estado de carga/vacío del
  // módulo sin fallar por subpropiedades indefinidas en un objeto parcial.
  if (p.includes('/scm/')) return { status: 200, body: {} }
  if (/(dashboard|resumen|kpis|kpi|estadisticas|tablero|metricas|balance|planta)/.test(p)) {
    return { status: 404, body: { detail: 'mock' } }
  }
  return { status: 200, body: [] }
}

async function verificarContrasteEnPagina(page) {
  return page.evaluate(() => {
    const parseRgb = str => {
      const m = str && str.match(/rgba?\((\d+),\s*(\d+),\s*(\d+)(?:,\s*([\d.]+))?\)/)
      if (!m) return null
      return { r: Number(m[1]), g: Number(m[2]), b: Number(m[3]), a: m[4] === undefined ? 1 : Number(m[4]) }
    }
    const lum = ({ r, g, b }) => {
      const f = v => {
        const x = v / 255
        return x <= 0.03928 ? x / 12.92 : Math.pow((x + 0.055) / 1.055, 2.4)
      }
      return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)
    }
    const ratio = (c1, c2) => {
      const l1 = lum(c1)
      const l2 = lum(c2)
      return (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05)
    }
    const fondoEfectivo = el => {
      let cur = el
      while (cur && cur !== document.documentElement) {
        const bg = parseRgb(getComputedStyle(cur).backgroundColor)
        if (bg && bg.a > 0.15) return bg
        cur = cur.parentElement
      }
      const rootBg = parseRgb(getComputedStyle(document.body).backgroundColor)
      return rootBg || { r: 247, g: 247, b: 247, a: 1 }
    }

    const fallos = []
    const nodos = document.querySelectorAll('h1,h2,h3,h4,h5,h6,p,span,a,button,label,th,td')
    let revisados = 0
    for (const el of nodos) {
      if (revisados > 250) break
      const txt = (el.textContent || '').trim()
      if (!txt || el.children.length > 0) continue
      const rect = el.getBoundingClientRect()
      if (rect.width < 2 || rect.height < 2) continue
      const cs = getComputedStyle(el)
      if (cs.visibility === 'hidden' || Number(cs.opacity) < 0.2) continue
      const fg = parseRgb(cs.color)
      if (!fg || fg.a < 0.2) continue
      const bg = fondoEfectivo(el)
      const fontSize = parseFloat(cs.fontSize) || 14
      const umbral = fontSize >= 24 ? 3.0 : 4.5
      const r = ratio(fg, bg)
      revisados += 1
      if (r < umbral) {
        fallos.push({ texto: txt.slice(0, 40), ratio: Number(r.toFixed(2)), umbral })
        if (fallos.length >= 5) break
      }
    }
    return fallos
  })
}

async function main() {
  if (!fs.existsSync(path.join(DIST_DIR, 'index.html'))) {
    throw new Error(`No existe ${DIST_DIR}/index.html. Compila el frontend antes de correr humo.cjs.`)
  }
  fs.mkdirSync(SALIDA, { recursive: true })

  const workspaces = extraerRutasWorkspaces()
  const baseUrlEnv = process.env.BASE_URL
  const srv = baseUrlEnv ? null : await iniciarServidorEstatico(DIST_DIR)
  const baseUrl = baseUrlEnv || srv.baseUrl

  console.log(`[Humo] Base URL: ${baseUrl} | Modos: ${MODOS.join(', ')} | Espacios: ${workspaces.length}`)

  const browser = await chromium.launch({
    executablePath: CHROME,
    args: ['--no-sandbox', '--disable-dev-shm-usage'],
  })

  const errores = []

  try {
    for (const modo of MODOS) {
      // 1) Probar /login sin sesión
      {
        const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } })
        await ctx.addInitScript(m => {
          localStorage.setItem('tw-apariencia', JSON.stringify({ state: { modo: m }, version: 0 }))
        }, modo)
        const page = await ctx.newPage()
        await page.route('**/api/**', route => {
          const r = respuestaApiMock(route.request().url())
          route.fulfill({
            status: r.status,
            contentType: 'application/json',
            body: JSON.stringify(r.body),
          })
        })
        const pageErrs = []
        page.on('pageerror', err => pageErrs.push(err.message))
        page.on('console', msg => {
          if (msg.type() === 'error' && /Minified React error|Maximum update depth/i.test(msg.text())) {
            pageErrs.push(msg.text())
          }
        })

        await page.goto(`${baseUrl}/login`, { waitUntil: 'domcontentloaded', timeout: 30000 })
        await page.waitForTimeout(800)
        const rootLen = await page.evaluate(() => (document.getElementById('root')?.innerHTML || '').trim().length)
        if (rootLen === 0) errores.push(`[${modo}] /login: #root vacío`)
        if (pageErrs.length) errores.push(`[${modo}] /login: ${pageErrs.join(' | ')}`)
        await page.screenshot({ path: path.join(SALIDA, `${modo}_login.png`) })
        await ctx.close()
      }

      // 2) Probar rutas autenticadas de todos los WORKSPACES
      const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } })
      await ctx.addInitScript(({ user, m }) => {
        localStorage.setItem('access_token', 'humo-token-simulado')
        localStorage.setItem('cliente_activo', JSON.stringify({ codigo: 'humo', nombre: 'Empresa Humo' }))
        localStorage.setItem(
          'auth-storage',
          JSON.stringify({
            state: {
              user,
              token: 'humo-token-simulado',
              isAuthenticated: true,
              modulos: ['*'],
              portal: null,
            },
            version: 0,
          })
        )
        localStorage.setItem('tw-apariencia', JSON.stringify({ state: { modo: m }, version: 0 }))
      }, { user: USUARIO_MOCK, m: modo })

      const page = await ctx.newPage()
      await page.route('**/api/**', route => {
        const r = respuestaApiMock(route.request().url())
        route.fulfill({
          status: r.status,
          contentType: 'application/json',
          body: JSON.stringify(r.body),
        })
      })
      // Bloquear iframes externos (Power BI, Google Fonts lentos) para que no cuelguen la prueba
      await page.route('https://app.powerbi.com/**', route => route.abort())

      for (const ws of workspaces) {
        const pageErrs = []
        const onPageErr = err => pageErrs.push(err.message)
        const onConsole = msg => {
          if (msg.type() === 'error' && /Minified React error|Maximum update depth/i.test(msg.text())) {
            pageErrs.push(msg.text())
          }
        }
        page.on('pageerror', onPageErr)
        page.on('console', onConsole)

        try {
          await page.goto(`${baseUrl}${ws.path}`, { waitUntil: 'networkidle', timeout: 30000 })
          await page.waitForSelector('main', { timeout: 10000 })
          await page.waitForTimeout(350)

          const check = await page.evaluate(() => {
            const root = document.getElementById('root')
            const main = document.querySelector('main')
            const header = document.querySelector('header.MuiAppBar-root')
            const nav = document.querySelector('nav[aria-label="Navegación principal"]')
            const gapTop =
              header && nav ? Math.abs(nav.getBoundingClientRect().top - header.getBoundingClientRect().bottom) : 0
            return {
              rootEmpty: !root || root.innerHTML.trim().length === 0,
              hasMain: Boolean(main),
              gapTop,
            }
          })

          // Comprobar regresión a84f19b tras 800 px de scroll
          await page.evaluate(() => window.scrollTo(0, 800))
          await page.waitForTimeout(180)
          const gapScroll = await page.evaluate(() => {
            const header = document.querySelector('header.MuiAppBar-root')
            const nav = document.querySelector('nav[aria-label="Navegación principal"]')
            if (!header || !nav) return 0
            // Si el documento es más corto que 800px, sticky se queda en top: 61px;
            // solo medimos brecha si el panel sigue visible arriba y pegado a la cabecera.
            return Math.abs(nav.getBoundingClientRect().top - header.getBoundingClientRect().bottom)
          })
          await page.evaluate(() => window.scrollTo(0, 0))

          if (check.rootEmpty) errores.push(`[${modo}] ${ws.path}: #root vacío`)
          if (!check.hasMain) errores.push(`[${modo}] ${ws.path}: falta <main>`)
          if (check.gapTop > 1.5) errores.push(`[${modo}] ${ws.path}: brecha cabecera-panel al cargar (${check.gapTop.toFixed(1)}px)`)
          if (gapScroll > 1.5) errores.push(`[${modo}] ${ws.path}: brecha cabecera-panel tras scroll (${gapScroll.toFixed(1)}px)`)
          if (pageErrs.length) errores.push(`[${modo}] ${ws.path}: ${pageErrs.join(' | ')}`)

          if (VERIFICAR_CONTRASTE) {
            const fallosContraste = await verificarContrasteEnPagina(page)
            if (fallosContraste.length > 0) {
              errores.push(
                `[${modo}] ${ws.path}: contraste insuficiente -> ${fallosContraste
                  .map(f => `"${f.texto}" (${f.ratio}:1 < ${f.umbral}:1)`)
                  .join(', ')}`
              )
            }
          }

          await page.screenshot({ path: path.join(SALIDA, `${modo}_${ws.id}.png`) })
          console.log(`  OK [${modo}] ${ws.id} (${ws.path}) | gap=${check.gapTop.toFixed(1)}px / scroll=${gapScroll.toFixed(1)}px`)
        } catch (err) {
          errores.push(`[${modo}] ${ws.path}: ${err.message}`)
          console.error(`  FAIL [${modo}] ${ws.id} (${ws.path}): ${err.message}`)
        } finally {
          page.off('pageerror', onPageErr)
          page.off('console', onConsole)
        }
      }

      await ctx.close()
    }
  } finally {
    await browser.close()
    if (srv) srv.server.close()
  }

  if (errores.length > 0) {
    console.error(`\n[Humo] FALLÓ con ${errores.length} error(es):`)
    for (const e of errores) console.error(' -', e)
    process.exit(1)
  }

  console.log('\n[Humo] TODAS LAS PANTALLAS PASARON EN VERDE.')
}

main().catch(err => {
  console.error('[Humo] Error fatal:', err)
  process.exit(1)
})
