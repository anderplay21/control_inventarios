#!/usr/bin/env node
/**
 * Candado trinquete de colores literales (`hex` y `rgba()`).
 *
 * - Prohíbe agregar nuevos colores hexadecimales o `rgba()` en `src/pages/` y `src/components/`.
 * - Excluye `compartido/marca.ts`, `theme/theme.ts` y archivos de generación PDF (`jspdf`).
 * - Compara el conteo actual contra `frontend/tools/colores_permitidos.json`:
 *   el número solo puede bajar; si sube en cualquier archivo o en el total, falla (exit 1).
 *
 * Uso:
 *   node tools/trinquete_colores.cjs              # verifica (CI)
 *   node tools/trinquete_colores.cjs --actualizar # regenera colores_permitidos.json
 */
const fs = require('fs')
const path = require('path')

const FRONTEND_DIR = process.env.FRONTEND_DIR || path.resolve(__dirname, '..')
const PERMITIDOS_PATH = path.join(FRONTEND_DIR, 'tools/colores_permitidos.json')
const ACTUALIZAR = process.argv.includes('--actualizar')

const COLOR_RE = /#[0-9A-Fa-f]{3,8}\b|rgba?\([^)]+\)/g

function listar(dir) {
  const out = []
  if (!fs.existsSync(dir)) return out
  for (const ent of fs.readdirSync(dir, { withFileTypes: true })) {
    const full = path.join(dir, ent.name)
    if (ent.isDirectory()) out.push(...listar(full))
    else if (ent.isFile() && /\.(tsx|ts)$/.test(ent.name)) out.push(full)
  }
  return out
}

function excluido(filePath, content) {
  const norm = filePath.replace(/\\/g, '/')
  if (/pdf|imprimir|exportar/i.test(path.basename(norm))) return true
  if (/from\s+['"]jspdf['"]|jspdf-autotable/i.test(content)) return true
  if (norm.endsWith('/marca.ts') || norm.endsWith('/theme.ts')) return true
  return false
}

function escanear() {
  const archivos = [
    ...listar(path.join(FRONTEND_DIR, 'src/pages')),
    ...listar(path.join(FRONTEND_DIR, 'src/components')),
  ].sort()

  const porArchivo = {}
  let total = 0

  for (const f of archivos) {
    const content = fs.readFileSync(f, 'utf8')
    if (excluido(f, content)) continue
    const matches = content.match(COLOR_RE)
    if (matches && matches.length > 0) {
      const rel = path.relative(FRONTEND_DIR, f).replace(/\\/g, '/')
      porArchivo[rel] = matches.length
      total += matches.length
    }
  }

  return { total, porArchivo }
}

function main() {
  const actual = escanear()

  if (ACTUALIZAR || !fs.existsSync(PERMITIDOS_PATH)) {
    fs.writeFileSync(PERMITIDOS_PATH, JSON.stringify(actual, null, 2) + '\n', 'utf8')
    console.log(`[Trinquete] Generado ${PERMITIDOS_PATH} (total=${actual.total}, archivos=${Object.keys(actual.porArchivo).length})`)
    return
  }

  const base = JSON.parse(fs.readFileSync(PERMITIDOS_PATH, 'utf8'))
  const violaciones = []

  for (const [archivo, count] of Object.entries(actual.porArchivo)) {
    const permitido = base.porArchivo[archivo] || 0
    if (count > permitido) {
      violaciones.push(`${archivo}: ${count} colores literales (máximo permitido: ${permitido})`)
    }
  }

  if (actual.total > base.total || violaciones.length > 0) {
    console.error(`[Trinquete] FALLÓ: aparecieron nuevos colores literales (actual=${actual.total} > base=${base.total}).`)
    console.error('Usa tokens semánticos `VAR.*` de `@/config/marca` en lugar de hexadecimales o rgba() literales:')
    for (const v of violaciones) console.error(' -', v)
    process.exit(1)
  }

  console.log(`[Trinquete] OK: ${actual.total} <= ${base.total} colores literales permitidos.`)
}

main()
