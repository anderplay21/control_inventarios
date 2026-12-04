#!/usr/bin/env node
/**
 * Codemod basado en el AST de TypeScript para migrar colores hexadecimales
 * escritos a mano en `src/pages/` y `src/components/` a tokens semánticos `VAR.*`.
 *
 * - Regla dependiente de la propiedad (`color`/`fill` vs `bgcolor`/`backgroundColor` vs `border*`/`stroke`).
 * - Omite archivos de generación PDF (jsPDF / autoTable) y llamadas a `alpha(...)`.
 * - Los casos ambiguos se dejan intactos y se reportan en `docs/MODOS_VISUALES.md`.
 *
 * Uso:
 *   node tools/codemod_colores.cjs [--dry] [--filtro=EAM] [--reporte=../docs/MODOS_VISUALES.md]
 */
const fs = require('fs')
const path = require('path')
const ts = require('typescript')

const FRONTEND_DIR = process.env.FRONTEND_DIR || path.resolve(__dirname, '..')
const args = process.argv.slice(2)
const DRY = args.includes('--dry')
const filtroArg = args.find(a => a.startsWith('--filtro='))
const FILTRO = filtroArg ? filtroArg.slice('--filtro='.length) : null
const reporteArg = args.find(a => a.startsWith('--reporte='))
const REPORTE_PATH = reporteArg ? reporteArg.slice('--reporte='.length) : null

const PROPS_TEXTO = new Set(['color', 'fill'])
const PROPS_FONDO = new Set(['bgcolor', 'backgroundColor', 'background'])
const PROPS_BORDE = new Set([
  'borderColor',
  'borderTopColor',
  'borderBottomColor',
  'borderLeftColor',
  'borderRightColor',
  'stroke',
  'outlineColor',
])

const MAPA_TEXTO = {
  '#1A1A1A': 'VAR.textoPrincipal',
  '#1E293B': 'VAR.textoPrincipal',
  '#0F172A': 'VAR.textoPrincipal',
  '#111827': 'VAR.textoPrincipal',
  '#0D0D0D': 'VAR.textoPrincipal',
  '#262626': 'VAR.textoPrincipal',
  '#333333': 'VAR.textoPrincipal',
  '#333': 'VAR.textoPrincipal',
  '#64748B': 'VAR.textoSecundario',
  '#6B7280': 'VAR.textoSecundario',
  '#475569': 'VAR.textoSecundario',
  '#4B5563': 'VAR.textoSecundario',
  '#525866': 'VAR.textoSecundario',
  '#374151': 'VAR.textoSecundario',
  '#4D4D4D': 'VAR.textoSecundario',
  '#94A3B8': 'VAR.textoTerciario',
  '#9CA3AF': 'VAR.textoTerciario',
  '#8C8C8C': 'VAR.textoTerciario',
  '#737373': 'VAR.textoTerciario',
  '#DC2626': 'VAR.peligro',
  '#EF4444': 'VAR.peligro',
  '#B91C1C': 'VAR.peligroTexto',
  '#16A34A': 'VAR.exito',
  '#15803D': 'VAR.exitoTexto',
  '#059669': 'VAR.exito',
  '#10B981': 'VAR.exito',
  '#D97706': 'VAR.alerta',
  '#F59E0B': 'VAR.alerta',
  '#B45309': 'VAR.alertaTexto',
  '#CA8A04': 'VAR.alerta',
  '#2563EB': 'VAR.informacion',
  '#3B82F6': 'VAR.informacion',
  '#2F6FEB': 'VAR.informacion',
  '#0369A1': 'VAR.informacion',
  '#0284C7': 'VAR.informacion',
  '#7C3AED': 'VAR.cat[3]',
}

const MAPA_FONDO = {
  '#FFFFFF': 'VAR.superficie',
  '#FFF': 'VAR.superficie',
  WHITE: 'VAR.superficie',
  '#F8FAFC': 'VAR.fondoSutil',
  '#F1F5F9': 'VAR.fondoSutil',
  '#F3F4F6': 'VAR.fondoSutil',
  '#F7F7F7': 'VAR.fondoSutil',
  '#F5F7F8': 'VAR.fondoSutil',
  '#FBFBFA': 'VAR.fondoSutil',
  '#FCFCFD': 'VAR.fondoSutil',
  '#F9FAFB': 'VAR.fondoSutil',
  '#FEF2F2': 'VAR.peligroSuave',
  '#FEE2E2': 'VAR.peligroSuave',
  '#ECFDF5': 'VAR.exitoSuave',
  '#F0FDF4': 'VAR.exitoSuave',
  '#DCFCE7': 'VAR.exitoSuave',
  '#D1FAE5': 'VAR.exitoSuave',
  '#FFFBEB': 'VAR.alertaSuave',
  '#FEF3C7': 'VAR.alertaSuave',
  '#FEFCE8': 'VAR.alertaSuave',
  '#EFF6FF': 'VAR.informacionSuave',
  '#EAF1FE': 'VAR.acentoSuave',
  '#DBEAFE': 'VAR.informacionSuave',
  '#E0F2FE': 'VAR.informacionSuave',
}

const MAPA_BORDE = {
  '#E5E7EB': 'VAR.divisor',
  '#F1F5F9': 'VAR.divisor',
  '#E5E5E5': 'VAR.divisor',
  '#E2E8F0': 'VAR.borde',
  '#CBD5E1': 'VAR.borde',
  '#D1D5DB': 'VAR.borde',
  '#D4D4D4': 'VAR.borde',
  '#FECACA': 'VAR.peligro',
  '#FCA5A5': 'VAR.peligro',
  '#BBF7D0': 'VAR.exito',
  '#86EFAC': 'VAR.exito',
  '#FDE68A': 'VAR.alerta',
  '#FCD34D': 'VAR.alerta',
  '#BFDBFE': 'VAR.informacion',
  '#93C5FD': 'VAR.informacion',
}

const HEX_EXACTO = /^#[0-9A-Fa-f]{3,8}$/

function listarArchivos(dir) {
  const salida = []
  if (!fs.existsSync(dir)) return salida
  for (const ent of fs.readdirSync(dir, { withFileTypes: true })) {
    const full = path.join(dir, ent.name)
    if (ent.isDirectory()) {
      salida.push(...listarArchivos(full))
    } else if (ent.isFile() && /\.(tsx|ts)$/.test(ent.name)) {
      salida.push(full)
    }
  }
  return salida
}

function esArchivoPdfOExcluido(filePath, content) {
  const norm = filePath.replace(/\\/g, '/')
  if (/pdf|imprimir|exportar/i.test(path.basename(norm))) return true
  if (/from\s+['"]jspdf['"]|jspdf-autotable/i.test(content)) return true
  if (norm.endsWith('/marca.ts') || norm.endsWith('/theme.ts')) return true
  return false
}

function resolverToken(propName, rawValue) {
  const norm = rawValue.trim().toUpperCase()
  if (PROPS_TEXTO.has(propName)) return MAPA_TEXTO[norm] || null
  if (PROPS_FONDO.has(propName)) return MAPA_FONDO[norm] || null
  if (PROPS_BORDE.has(propName)) return MAPA_BORDE[norm] || null
  return null
}

const CONTENEDORES_ESTILO = new Set([
  'sx',
  'style',
  'contentStyle',
  'itemStyle',
  'labelStyle',
  'wrapperStyle',
])

/**
 * Solo migramos propiedades dentro de objetos de estilo (`sx`, `style`, etc.)
 * para evitar reemplazar campos de datos (p. ej. `{ color: '#DC2626' }` en
 * arreglos de KPIs) que luego se pasan a `alpha(item.color, 0.12)` de MUI.
 */
function estaDentroDeEstilo(node) {
  let cur = node.parent
  let enEstilo = false
  while (cur) {
    if (ts.isCallExpression(cur) && ts.isIdentifier(cur.expression) && cur.expression.text === 'alpha') {
      return false
    }
    if (ts.isJsxAttribute(cur) && ts.isIdentifier(cur.name) && CONTENEDORES_ESTILO.has(cur.name.text)) {
      enEstilo = true
    }
    if (
      ts.isPropertyAssignment(cur) &&
      (ts.isIdentifier(cur.name) || ts.isStringLiteral(cur.name)) &&
      CONTENEDORES_ESTILO.has(cur.name.text)
    ) {
      enEstilo = true
    }
    cur = cur.parent
  }
  return enEstilo
}

function procesarArchivo(filePath) {
  const content = fs.readFileSync(filePath, 'utf8')
  if (esArchivoPdfOExcluido(filePath, content)) {
    return { reemplazos: 0, pendientes: [] }
  }

  const sf = ts.createSourceFile(filePath, content, ts.ScriptTarget.Latest, true, ts.ScriptKind.TSX)
  const edits = []
  const pendientes = []
  let usaVar = false

  function visitar(node) {
    // Caso 1: PropertyAssignment dentro de objetos de estilo (`sx={{ color: '#64748B', bgcolor: '#FFFFFF' }}`)
    if (
      ts.isPropertyAssignment(node) &&
      (ts.isIdentifier(node.name) || ts.isStringLiteral(node.name)) &&
      estaDentroDeEstilo(node)
    ) {
      const propName = node.name.text
      const init = node.initializer
      if (ts.isStringLiteral(init)) {
        const val = init.text.trim()
        if (HEX_EXACTO.test(val) || val.toLowerCase() === 'white') {
          const token = resolverToken(propName, val)
          if (token) {
            edits.push({ start: init.getStart(sf), end: init.getEnd(), text: token })
            usaVar = true
          } else {
            const { line } = sf.getLineAndCharacterOfPosition(init.getStart(sf))
            pendientes.push({ line: line + 1, prop: propName, valor: val })
          }
        }
      }
    }

    // Caso 2: JsxAttribute directo solo en atributos SVG (`fill`, `stroke`) — nunca `color` en props de componentes React (p. ej. KPICard que pasa `color` a `alpha()`)
    if (ts.isJsxAttribute(node) && ts.isIdentifier(node.name) && node.initializer && ts.isStringLiteral(node.initializer)) {
      const propName = node.name.text
      if (propName === 'fill' || propName === 'stroke') {
        const val = node.initializer.text.trim()
        if (HEX_EXACTO.test(val) || val.toLowerCase() === 'white') {
          const token = resolverToken(propName, val)
          if (token) {
            edits.push({
              start: node.initializer.getStart(sf),
              end: node.initializer.getEnd(),
              text: `{${token}}`,
            })
            usaVar = true
          } else {
            const { line } = sf.getLineAndCharacterOfPosition(node.initializer.getStart(sf))
            pendientes.push({ line: line + 1, prop: propName, valor: val })
          }
        }
      }
    }

    ts.forEachChild(node, visitar)
  }

  visitar(sf)

  if (edits.length === 0) {
    return { reemplazos: 0, pendientes }
  }

  // Aplicar ediciones de atrás hacia adelante para no desplazar offsets
  edits.sort((a, b) => b.start - a.start)
  let nuevo = content
  for (const e of edits) {
    nuevo = nuevo.slice(0, e.start) + e.text + nuevo.slice(e.end)
  }

  // Asegurar import de `VAR` desde `@/config/marca` usando el AST (soporta imports multilínea)
  if (usaVar) {
    const sfNuevo = ts.createSourceFile(filePath, nuevo, ts.ScriptTarget.Latest, true, ts.ScriptKind.TSX)
    let yaImportado = false
    let marcaImport = null
    let ultimoImportEnd = 0

    for (const st of sfNuevo.statements) {
      if (ts.isImportDeclaration(st)) {
        ultimoImportEnd = st.getEnd()
        const mod = ts.isStringLiteral(st.moduleSpecifier) ? st.moduleSpecifier.text : ''
        const bindings = st.importClause && st.importClause.namedBindings
        if (bindings && ts.isNamedImports(bindings)) {
          for (const el of bindings.elements) {
            if (el.name.text === 'VAR') yaImportado = true
          }
          if (mod === '@/config/marca') marcaImport = { st, bindings }
        }
      }
    }

    if (!yaImportado) {
      if (marcaImport) {
        const lastEl = marcaImport.bindings.elements[marcaImport.bindings.elements.length - 1]
        if (lastEl) {
          const pos = lastEl.getEnd()
          nuevo = nuevo.slice(0, pos) + ', VAR' + nuevo.slice(pos)
        }
      } else if (ultimoImportEnd > 0) {
        nuevo = nuevo.slice(0, ultimoImportEnd) + "\nimport { VAR } from '@/config/marca'" + nuevo.slice(ultimoImportEnd)
      } else {
        nuevo = "import { VAR } from '@/config/marca'\n" + nuevo
      }
    }
  }

  if (!DRY) {
    fs.writeFileSync(filePath, nuevo, 'utf8')
  }

  return { reemplazos: edits.length, pendientes }
}

function main() {
  const archivos = [
    ...listarArchivos(path.join(FRONTEND_DIR, 'src/pages')),
    ...listarArchivos(path.join(FRONTEND_DIR, 'src/components')),
  ].filter(f => {
    if (!FILTRO) return true
    const base = path.basename(f)
    return base.startsWith(FILTRO) || f.replace(/\\/g, '/').includes(`/${FILTRO.toLowerCase()}/`)
  })

  let totalReemplazos = 0
  let archivosModificados = 0
  const todosPendientes = []

  for (const f of archivos) {
    const res = procesarArchivo(f)
    if (res.reemplazos > 0) {
      totalReemplazos += res.reemplazos
      archivosModificados += 1
    }
    for (const p of res.pendientes) {
      todosPendientes.push({
        archivo: path.relative(FRONTEND_DIR, f).replace(/\\/g, '/'),
        ...p,
      })
    }
  }

  console.log(
    `[Codemod] ${DRY ? '(DRY) ' : ''}Filtro=${FILTRO || 'TODOS'} | Archivos=${archivos.length} | Modificados=${archivosModificados} | Reemplazos=${totalReemplazos} | Pendientes=${todosPendientes.length}`
  )

  if (REPORTE_PATH) {
    const abs = path.resolve(FRONTEND_DIR, REPORTE_PATH)
    const prev = fs.existsSync(abs) ? fs.readFileSync(abs, 'utf8') : '# Modos Visuales\n'
    const marcador = '## Pendientes manuales del codemod'
    const idx = prev.indexOf(marcador)
    const cabecera = idx >= 0 ? prev.slice(0, idx) : `${prev}\n`
    const muestra = todosPendientes.slice(0, 80)
    const tabla =
      `${marcador}\n\n` +
      `Total de reemplazos automáticos aplicados: **${totalReemplazos}** en **${archivosModificados}** archivos. ` +
      `Casos ambiguos conservados sin adivinar: **${todosPendientes.length}**.\n\n` +
      `| Archivo | Línea | Propiedad | Valor |\n|---|---:|---|---|\n` +
      muestra.map(p => `| \`${p.archivo}\` | ${p.line} | \`${p.prop}\` | \`${p.valor}\` |`).join('\n') +
      (todosPendientes.length > muestra.length
        ? `\n\n*(Mostrando ${muestra.length} de ${todosPendientes.length} pendientes; el inventario completo se controla mediante \`frontend/tools/colores_permitidos.json\`.)*\n`
        : '\n')
    fs.writeFileSync(abs, cabecera + tabla, 'utf8')
    console.log(`[Codemod] Reporte actualizado en ${abs}`)
  }
}

main()
