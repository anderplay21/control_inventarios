/**
 * Identidad de TittanWare, en un solo lugar.
 *
 * La plataforma es multicliente: el nombre y el logo de la empresa que la usa
 * salen del registro de clientes. Lo de acá es la marca del producto, que es de
 * quien lo desarrolla y no de ninguno de sus clientes.
 */
export const MARCA = {
  nombre: 'TittanWare',
  /** Como se escribe en el logo: en versales y con espaciado. */
  logotipo: 'TITTANWARE',
  /** Versión breve, para el encabezado y espacios estrechos. */
  corto: 'TITTANWARE',
  /** Dos letras, para el distintivo cuadrado cuando el panel está plegado. */
  sigla: 'TW',
  lema: 'Tecnología que fortalece · Soluciones que trascienden',
  descripcion: 'Control, visibilidad y eficiencia operacional.',
  get legal() {
    return `© ${new Date().getFullYear()} TittanWare · Todos los derechos reservados`
  },
} as const

/**
 * La escala de grises de la marca.
 *
 * El logo es monocromo, así que toda la estructura —fondos, superficies,
 * texto, bordes— sale de acá. Los tonos están escalonados a propósito: dos
 * superficies contiguas nunca deben usar el mismo, o se funden y el ojo pierde
 * dónde termina un panel y empieza el otro.
 */
export const PALETA = {
  /** Abismo: el panel más profundo, el que va al fondo de todo. */
  abismo: '#0D0D0D',
  /** Tinta: barra lateral, encabezados, texto principal. */
  tinta: '#1A1A1A',
  /** Carbón: bordes sobre superficie oscura, estados intermedios. */
  carbon: '#333333',
  /** Grafito: texto secundario fuerte, iconos, extremo de degradados. */
  grafito: '#4D4D4D',
  /** Acero: texto secundario, bordes, elementos inactivos. */
  acero: '#8C8C8C',
  /** Niebla: separadores y superficies suaves. */
  niebla: '#E5E5E5',
  /** Bruma: el fondo del área de contenido. */
  bruma: '#F7F7F7',
  /** Lienzo: tarjetas y superficies elevadas. */
  lienzo: '#FFFFFF',
} as const

/**
 * El único color de la interfaz.
 *
 * La marca es monocroma, pero una herramienta que se mira ocho horas al día
 * necesita que se distinga de un vistazo qué es pulsable y qué está activo.
 * Un solo acento lo resuelve sin volver la pantalla un arcoíris: si todo es
 * gris, hay que leer el texto para saber dónde está uno parado.
 */
export const ACENTO = {
  /** Sobre fondo claro: enlaces, botones, foco, dato destacado. */
  base: '#2F6FEB',
  /** El extremo oscuro de los degradados y los estados presionados. */
  profundo: '#1B4FB8',
  /**
   * Sobre fondo oscuro. El tono base no llega a separarse del casi negro de la
   * barra lateral, así que ahí se usa este, más claro.
   */
  claro: '#7BA4F5',
  /** Para rellenos y halos muy suaves sobre fondo claro. */
  vapor: '#EAF1FE',
} as const

/**
 * Colores que significan algo.
 *
 * Estos NO son decoración y por eso no se vuelven grises: una llanta vencida
 * en rojo y una al día en verde se leen de un vistazo, y pintarlas del mismo
 * tono obligaría a leer el texto en cada fila. El acento es de la marca; esto
 * es del dato.
 */
export const ESTADO = {
  exito: '#16A34A',
  alerta: '#D97706',
  peligro: '#DC2626',
  informacion: ACENTO.base,
} as const

/**
 * El color de identidad de cualquier módulo. Antes cada uno tenía el suyo, y
 * la plataforma parecía veinte productos distintos pegados.
 */
export const COLOR_MODULO = ACENTO.base
export const COLOR_MODULO_CLARO = ACENTO.profundo

/**
 * El mismo papel, sobre superficies oscuras.
 *
 * La barra lateral y el panel de espacios son casi negros: ni el tinta ni el
 * acento base se despegan de ese fondo. Ahí el acento es su tono claro.
 */
export const COLOR_MODULO_SOBRE_OSCURO = ACENTO.claro

/**
 * Series de las gráficas.
 *
 * Es el único sitio donde hacen falta varios colores a la vez: en una torta o
 * en varias líneas, cada serie tiene que distinguirse de la de al lado o el
 * gráfico no se puede leer. En vez de ocho tonos saturados sin relación, esta
 * escala va del acento al gris pasando por tonos vecinos, así que sigue
 * pareciendo la misma marca.
 *
 * Está ordenada por contraste: las primeras se separan mejor entre sí, que es
 * lo que importa cuando la gráfica solo tiene dos o tres series.
 */
export const SERIES = [
  '#2F6FEB', // acento
  '#1A1A1A', // tinta
  '#7BA4F5', // acento claro
  '#4D4D4D', // grafito
  '#1B4FB8', // acento profundo
  '#8C8C8C', // acero
  '#A8C4F8', // acento muy claro
  '#333333', // carbón
] as const

/**
 * Las superficies, de la más profunda a la más elevada.
 *
 * Se nombran por su papel y no por su color para que la jerarquía sea
 * explícita: el panel de espacios va detrás de la barra lateral, y la barra
 * lateral detrás del contenido.
 */
export const SUPERFICIE = {
  espacios: PALETA.abismo,
  barra: PALETA.tinta,
  /** La línea que separa los dos paneles oscuros, que si no se funden. */
  divisorOscuro: 'rgba(255,255,255,0.08)',
  contenido: PALETA.bruma,
  tarjeta: PALETA.lienzo,
  divisor: PALETA.niebla,
} as const

/**
 * Tokens cinematográficos («luz azul sobre acero oscuro»).
 *
 * Centralizados aquí para que ningún componente escriba hexadecimales sueltos
 * ni sombras o vidrios ad-hoc fuera del presupuesto de rendimiento.
 */
export const ESCENARIO = {
  /** Texto principal sobre abismo o tinta (contraste AAA). */
  textoPrimario: '#F5F7FA',
  /** Texto secundario AA sobre tinta (#1A1A1A -> ~6.7:1) y abismo (#0D0D0D). */
  textoSecundario: '#A6ADBB',
  /** Superficie elevada oscura (tarjetas y pósters en Command Center / portadas). */
  tarjetaOscura: '#14161B',
  /** Fondo sólido al 96 % para reemplazar vidrio en modo rendimiento reducido. */
  solidoOscuro96: 'rgba(13, 15, 20, 0.96)',
  /** Vidrio ahumado oscuro (solo paleta Ctrl+K, menús y popovers en modo alto). */
  vidrioOscuro: 'rgba(13, 15, 20, 0.80)',
  /** Vidrio claro (solo popovers/tooltips claros en modo alto). */
  vidrioClaro: 'rgba(255, 255, 255, 0.88)',
  /** Fondo sólido claro al 96 % para modo reducido. */
  solidoClaro96: 'rgba(255, 255, 255, 0.96)',
  /** Borde de luz 1 px: degradado sutil del acento azul a transparente. */
  bordeLuz: 'linear-gradient(135deg, rgba(47, 111, 235, 0.55) 0%, rgba(123, 164, 245, 0.16) 45%, rgba(255, 255, 255, 0.06) 100%)',
  /** Línea de luz vertical/horizontal del acento. */
  lineaLuz: 'linear-gradient(180deg, rgba(123, 164, 245, 0.95) 0%, rgba(47, 111, 235, 0.85) 100%)',
  /** Resplandor ambiental fijo (radial azul sobre acero oscuro). */
  resplandorAzul: 'radial-gradient(60% 60% at 50% 0%, rgba(47, 111, 235, 0.24) 0%, rgba(27, 79, 184, 0.08) 45%, transparent 75%)',
  /** Viñeta periférica suave para dar profundidad al escenario oscuro. */
  vineta: 'radial-gradient(ellipse at center, transparent 52%, rgba(0, 0, 0, 0.45) 100%)',
  /** Relleno de opción activa en navegación oscura (acento al 30 % degradado). */
  activoNavegacion: 'linear-gradient(90deg, rgba(47, 111, 235, 0.30) 0%, rgba(47, 111, 235, 0.08) 100%)',
} as const

/**
 * Tokens semánticos de contenido (claro y oscuro).
 *
 * El modo oscuro está diseñado (no invertido): las superficies suben de tono
 * con la elevación (#0D0D0D → #16181D → #22252C), los estados usan tonos más
 * luminosos y el acento pasa a su variante clara donde hace falta contraste AA.
 */
export const TEMAS = {
  claro: {
    fondo: PALETA.bruma,
    superficie: PALETA.lienzo,
    superficieElevada: PALETA.lienzo,
    fondoSutil: '#F1F5F9',
    divisor: '#E5E7EB',
    borde: '#E2E8F0',
    textoPrincipal: PALETA.tinta,
    textoSecundario: '#525866',
    textoTerciario: '#6B7280',
    textoSobreAcento: PALETA.lienzo,
    acento: ACENTO.base,
    acentoSuave: ACENTO.vapor,
    acentoTexto: ACENTO.profundo,
    exito: ESTADO.exito,
    exitoSuave: '#ECFDF5',
    exitoTexto: '#15803D',
    alerta: ESTADO.alerta,
    alertaSuave: '#FFFBEB',
    alertaTexto: '#B45309',
    peligro: ESTADO.peligro,
    peligroSuave: '#FEF2F2',
    peligroTexto: '#B91C1C',
    informacion: ESTADO.informacion,
    informacionSuave: '#EFF6FF',
    informacionTexto: '#1D4ED8',
  },
  oscuro: {
    fondo: PALETA.abismo,
    superficie: '#16181D',
    superficieElevada: '#20232B',
    fondoSutil: '#1C1F26',
    divisor: 'rgba(255,255,255,0.09)',
    borde: 'rgba(255,255,255,0.14)',
    textoPrincipal: '#F3F4F6',
    textoSecundario: '#A6ADBB',
    textoTerciario: '#8B93A3',
    textoSobreAcento: PALETA.lienzo,
    acento: ACENTO.claro,
    acentoSuave: 'rgba(47, 111, 235, 0.20)',
    acentoTexto: ACENTO.claro,
    exito: '#4ADE80',
    exitoSuave: 'rgba(22, 163, 74, 0.18)',
    exitoTexto: '#86EFAC',
    alerta: '#FBBF24',
    alertaSuave: 'rgba(217, 119, 6, 0.20)',
    alertaTexto: '#FDE68A',
    peligro: '#F87171',
    peligroSuave: 'rgba(220, 38, 38, 0.20)',
    peligroTexto: '#FCA5A5',
    informacion: ACENTO.claro,
    informacionSuave: 'rgba(47, 111, 235, 0.20)',
    informacionTexto: '#93C5FD',
  },
} as const

/**
 * Tokens del armazón (cabecera, franja de módulos, panel lateral y portadas).
 * Independiente del contenido para soportar el modo «Escenario» (oscuro + claro).
 */
export const ARMAZON = {
  oscuro: {
    espacios: SUPERFICIE.espacios,
    barra: SUPERFICIE.barra,
    tarjeta: ESCENARIO.tarjetaOscura,
    cabeceraBg: `linear-gradient(90deg, ${PALETA.abismo} 0%, ${SUPERFICIE.barra} 60%, #171717 100%)`,
    cabeceraScroll: PALETA.abismo,
    texto: ESCENARIO.textoPrimario,
    textoSecundario: ESCENARIO.textoSecundario,
    divisor: SUPERFICIE.divisorOscuro,
    activo: ESCENARIO.activoNavegacion,
    hover: 'rgba(255,255,255,0.06)',
    vidrio: ESCENARIO.vidrioOscuro,
    solido96: ESCENARIO.solidoOscuro96,
    bordeLuz: ESCENARIO.bordeLuz,
    lineaLuz: ESCENARIO.lineaLuz,
    acento: ACENTO.claro,
  },
  claro: {
    espacios: '#ECEFF4',
    barra: PALETA.lienzo,
    tarjeta: PALETA.lienzo,
    cabeceraBg: PALETA.lienzo,
    cabeceraScroll: '#F8FAFC',
    texto: PALETA.tinta,
    textoSecundario: '#525866',
    divisor: '#E2E6EE',
    activo: 'linear-gradient(90deg, rgba(47, 111, 235, 0.14) 0%, rgba(47, 111, 235, 0.04) 100%)',
    hover: 'rgba(15, 23, 42, 0.05)',
    vidrio: ESCENARIO.vidrioClaro,
    solido96: ESCENARIO.solidoClaro96,
    bordeLuz: 'linear-gradient(135deg, rgba(47, 111, 235, 0.28) 0%, rgba(226, 230, 238, 0.9) 100%)',
    lineaLuz: `linear-gradient(180deg, ${ACENTO.base} 0%, ${ACENTO.profundo} 100%)`,
    acento: ACENTO.base,
  },
} as const

/** Paleta categórica de 8 tonos (conserva identidad entre claro y oscuro). */
export const CATEGORICA = {
  claro: [
    '#2F6FEB', // azul acento
    '#16A34A', // verde
    '#D97706', // ámbar
    '#7C3AED', // violeta
    '#0891B2', // cian
    '#DC2626', // rojo
    '#DB2777', // magenta
    '#475569', // pizarra
  ],
  oscuro: [
    '#7BA4F5', // azul acento claro
    '#4ADE80', // verde claro
    '#FBBF24', // ámbar claro
    '#A78BFA', // violeta claro
    '#22D3EE', // cian claro
    '#F87171', // rojo claro
    '#F472B6', // magenta claro
    '#94A3B8', // pizarra claro
  ],
} as const

/**
 * Referencias a variables CSS (`var(--tw-...)`) para cambiar entre Claro,
 * Escenario y Oscuro al instante sin volver a montar React.
 */
export const VAR = {
  // Contenido
  fondo: 'var(--tw-fondo)',
  superficie: 'var(--tw-superficie)',
  superficieElevada: 'var(--tw-superficie-elevada)',
  fondoSutil: 'var(--tw-fondo-sutil)',
  divisor: 'var(--tw-divisor)',
  borde: 'var(--tw-borde)',
  textoPrincipal: 'var(--tw-texto-1)',
  textoSecundario: 'var(--tw-texto-2)',
  textoTerciario: 'var(--tw-texto-3)',
  textoSobreAcento: 'var(--tw-texto-acento)',
  acento: 'var(--tw-acento)',
  acentoSuave: 'var(--tw-acento-suave)',
  acentoTexto: 'var(--tw-acento-texto)',
  exito: 'var(--tw-exito)',
  exitoSuave: 'var(--tw-exito-suave)',
  exitoTexto: 'var(--tw-exito-texto)',
  alerta: 'var(--tw-alerta)',
  alertaSuave: 'var(--tw-alerta-suave)',
  alertaTexto: 'var(--tw-alerta-texto)',
  peligro: 'var(--tw-peligro)',
  peligroSuave: 'var(--tw-peligro-suave)',
  peligroTexto: 'var(--tw-peligro-texto)',
  informacion: 'var(--tw-info)',
  informacionSuave: 'var(--tw-info-suave)',
  informacionTexto: 'var(--tw-info-texto)',
  // Armazón
  armazonEspacios: 'var(--tw-armazon-espacios)',
  armazonBarra: 'var(--tw-armazon-barra)',
  armazonTarjeta: 'var(--tw-armazon-tarjeta)',
  armazonCabeceraBg: 'var(--tw-armazon-cabecera-bg)',
  armazonCabeceraScroll: 'var(--tw-armazon-cabecera-scroll)',
  armazonTexto: 'var(--tw-armazon-texto)',
  armazonTexto2: 'var(--tw-armazon-texto-2)',
  armazonDivisor: 'var(--tw-armazon-divisor)',
  armazonActivo: 'var(--tw-armazon-activo)',
  armazonHover: 'var(--tw-armazon-hover)',
  armazonVidrio: 'var(--tw-armazon-vidrio)',
  armazonSolido96: 'var(--tw-armazon-solido-96)',
  armazonBordeLuz: 'var(--tw-armazon-borde-luz)',
  armazonLineaLuz: 'var(--tw-armazon-linea-luz)',
  armazonAcento: 'var(--tw-armazon-acento)',
  // Categóricas
  cat: [
    'var(--tw-cat-0)',
    'var(--tw-cat-1)',
    'var(--tw-cat-2)',
    'var(--tw-cat-3)',
    'var(--tw-cat-4)',
    'var(--tw-cat-5)',
    'var(--tw-cat-6)',
    'var(--tw-cat-7)',
  ] as const,
} as const
