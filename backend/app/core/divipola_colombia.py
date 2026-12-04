"""Catálogo liviano DIVIPOLA de municipios y nodos logísticos de Colombia.

Permite buscar origen, destino y puntos de paso con coordenadas reales sin
depender de Nominatim ni de servicios externos de geocodificación en producción.
"""
from __future__ import annotations

import unicodedata
from typing import Dict, List, Tuple

# (codigo_divipola, municipio, departamento, lat, lng)
MUNICIPIOS_COLOMBIA: Tuple[Tuple[str, str, str, float, float], ...] = (
    ("11001", "Bogotá, D.C.", "Bogotá, D.C.", 4.7110, -74.0721),
    ("05001", "Medellín", "Antioquia", 6.2442, -75.5812),
    ("76001", "Cali", "Valle del Cauca", 3.4516, -76.5320),
    ("08001", "Barranquilla", "Atlántico", 10.9685, -74.7813),
    ("13001", "Cartagena de Indias", "Bolívar", 10.3910, -75.4794),
    ("68001", "Bucaramanga", "Santander", 7.1193, -73.1227),
    ("54001", "Cúcuta", "Norte de Santander", 7.8939, -72.5078),
    ("66001", "Pereira", "Risaralda", 4.8133, -75.6961),
    ("17001", "Manizales", "Caldas", 5.0689, -75.5174),
    ("63001", "Armenia", "Quindío", 4.5339, -75.6811),
    ("73001", "Ibagué", "Tolima", 4.4389, -75.2322),
    ("47001", "Santa Marta", "Magdalena", 11.2408, -74.1990),
    ("50001", "Villavicencio", "Meta", 4.1420, -73.6266),
    ("41001", "Neiva", "Huila", 2.9273, -75.2819),
    ("52001", "Pasto", "Nariño", 1.2136, -77.2811),
    ("19001", "Popayán", "Cauca", 2.4448, -76.6147),
    ("23001", "Montería", "Córdoba", 8.7479, -75.8814),
    ("20001", "Valledupar", "Cesar", 10.4631, -73.2532),
    ("70001", "Sincelejo", "Sucre", 9.3047, -75.3978),
    ("15001", "Tunja", "Boyacá", 5.5353, -73.3678),
    ("85001", "Yopal", "Casanare", 5.3378, -72.3959),
    ("44001", "Riohacha", "La Guajira", 11.5444, -72.9072),
    ("18001", "Florencia", "Caquetá", 1.6144, -75.6062),
    ("27001", "Quibdó", "Chocó", 5.6947, -76.6611),
    ("81001", "Arauca", "Arauca", 7.0847, -70.7591),
    ("86001", "Mocoa", "Putumayo", 1.1528, -76.6521),
    ("95001", "San José del Guaviare", "Guaviare", 2.5729, -72.6459),
    ("91001", "Leticia", "Amazonas", -4.2153, -69.9406),
    ("94001", "Inírida", "Guainía", 3.8653, -67.9239),
    ("97001", "Mitú", "Vaupés", 1.2578, -70.2336),
    ("99001", "Puerto Carreño", "Vichada", 6.1890, -67.4859),
    ("88001", "San Andrés", "Archipiélago de San Andrés", 12.5847, -81.7006),
    # Puertos, fronteras y corredores logísticos principales
    ("76109", "Buenaventura", "Valle del Cauca", 3.8801, -77.0312),
    ("52356", "Ipiales", "Nariño", 0.8247, -77.6419),
    ("52835", "Tumaco", "Nariño", 1.8067, -78.7647),
    ("44430", "Maicao", "La Guajira", 11.3832, -72.2432),
    ("05837", "Turbo", "Antioquia", 8.0926, -76.7282),
    ("05045", "Apartadó", "Antioquia", 7.8830, -76.6259),
    ("68081", "Barrancabermeja", "Santander", 7.0653, -73.8547),
    # Área metropolitana de Bogotá / Sabana
    ("25754", "Soacha", "Cundinamarca", 4.5794, -74.2168),
    ("25473", "Mosquera", "Cundinamarca", 4.7059, -74.2302),
    ("25286", "Funza", "Cundinamarca", 4.7164, -74.2120),
    ("25430", "Madrid", "Cundinamarca", 4.7324, -74.2642),
    ("25269", "Facatativá", "Cundinamarca", 4.8143, -74.3545),
    ("25175", "Chía", "Cundinamarca", 4.8616, -74.0325),
    ("25126", "Cajicá", "Cundinamarca", 4.9186, -74.0280),
    ("25817", "Tocancipá", "Cundinamarca", 4.9656, -73.9136),
    ("25899", "Zipaquirá", "Cundinamarca", 5.0221, -74.0048),
    ("25214", "Cota", "Cundinamarca", 4.8087, -74.1019),
    ("25799", "Tenjo", "Cundinamarca", 4.8722, -74.1445),
    ("25758", "Sopó", "Cundinamarca", 4.9082, -73.9430),
    ("25290", "Fusagasugá", "Cundinamarca", 4.3365, -74.3638),
    ("25307", "Girardot", "Cundinamarca", 4.3008, -74.8075),
    ("25875", "Villeta", "Cundinamarca", 5.0127, -74.4730),
    ("25320", "Guaduas", "Cundinamarca", 5.0696, -74.5981),
    # Antioquia / Oriente / Magdalena Medio
    ("05088", "Bello", "Antioquia", 6.3373, -75.5580),
    ("05266", "Envigado", "Antioquia", 6.1759, -75.5917),
    ("05360", "Itagüí", "Antioquia", 6.1846, -75.5991),
    ("05631", "Sabaneta", "Antioquia", 6.1515, -75.6166),
    ("05129", "Caldas", "Antioquia", 6.0911, -75.6357),
    ("05212", "Copacabana", "Antioquia", 6.3463, -75.5089),
    ("05308", "Girardota", "Antioquia", 6.3774, -75.4481),
    ("05079", "Barbosa", "Antioquia", 6.4381, -75.3314),
    ("05615", "Rionegro", "Antioquia", 6.1552, -75.3737),
    ("05318", "Guarne", "Antioquia", 6.2797, -75.4426),
    ("05440", "Marinilla", "Antioquia", 6.1736, -75.3361),
    ("05697", "El Santuario", "Antioquia", 6.1381, -75.2636),
    ("05591", "Puerto Triunfo", "Antioquia", 5.8722, -74.6403),
    ("05579", "Puerto Berrío", "Antioquia", 6.4906, -74.4042),
    ("05154", "Caucasia", "Antioquia", 7.9865, -75.1935),
    ("05390", "La Pintada", "Antioquia", 5.7478, -75.6056),
    ("05042", "Santa Fe de Antioquia", "Antioquia", 6.5569, -75.8281),
    # Valle del Cauca / Eje Cafetero / Tolima
    ("76892", "Yumbo", "Valle del Cauca", 3.5823, -76.4915),
    ("76520", "Palmira", "Valle del Cauca", 3.5394, -76.3036),
    ("76111", "Guadalajara de Buga", "Valle del Cauca", 3.9009, -76.2978),
    ("76834", "Tuluá", "Valle del Cauca", 4.0847, -76.1954),
    ("76147", "Cartago", "Valle del Cauca", 4.7464, -75.9117),
    ("76364", "Jamundí", "Valle del Cauca", 3.2607, -76.5350),
    ("76895", "Zarzal", "Valle del Cauca", 4.3951, -76.0715),
    ("66170", "Dosquebradas", "Risaralda", 4.8364, -75.6725),
    ("17174", "Chinchiná", "Caldas", 4.9825, -75.6039),
    ("17380", "La Dorada", "Caldas", 5.4539, -74.6647),
    ("63130", "Calarcá", "Quindío", 4.5289, -75.6410),
    ("73268", "Espinal", "Tolima", 4.1492, -74.8843),
    ("73349", "Honda", "Tolima", 5.2086, -74.7358),
    ("73443", "Mariquita", "Tolima", 5.1986, -74.8926),
    ("73449", "Melgar", "Tolima", 4.2048, -74.6408),
    ("73124", "Cajamarca", "Tolima", 4.4426, -75.4275),
    # Costa Caribe
    ("08758", "Soledad", "Atlántico", 10.9184, -74.7646),
    ("08433", "Malambo", "Atlántico", 10.8595, -74.7739),
    ("08638", "Sabanalarga", "Atlántico", 10.6296, -74.9206),
    ("13836", "Turbaco", "Bolívar", 10.3270, -75.4119),
    ("13430", "Magangué", "Bolívar", 9.2420, -74.7547),
    ("47189", "Ciénaga", "Magdalena", 11.0070, -74.2477),
    ("47288", "Fundación", "Magdalena", 10.5207, -74.1850),
    ("20011", "Aguachica", "Cesar", 8.3084, -73.6166),
    ("20060", "Bosconia", "Cesar", 9.9768, -73.8861),
    ("23417", "Lorica", "Córdoba", 9.2365, -75.8135),
    ("23660", "Sahagún", "Córdoba", 8.9462, -75.4428),
    ("23555", "Planeta Rica", "Córdoba", 8.4077, -75.5840),
    # Santanderes / Boyacá / Cauca / Huila
    ("68276", "Floridablanca", "Santander", 7.0622, -73.0864),
    ("68307", "Girón", "Santander", 7.0682, -73.1698),
    ("68547", "Piedecuesta", "Santander", 6.9879, -73.0497),
    ("68679", "San Gil", "Santander", 6.5553, -73.1336),
    ("68755", "Socorro", "Santander", 6.4684, -73.2602),
    ("68190", "Cimitarra", "Santander", 6.3143, -73.9498),
    ("54498", "Ocaña", "Norte de Santander", 8.2377, -73.3560),
    ("54518", "Pamplona", "Norte de Santander", 7.3757, -72.6480),
    ("15759", "Sogamoso", "Boyacá", 5.7143, -72.9339),
    ("15238", "Duitama", "Boyacá", 5.8245, -73.0341),
    ("15176", "Chiquinquirá", "Boyacá", 5.6183, -73.8167),
    ("15572", "Puerto Boyacá", "Boyacá", 5.9756, -74.5885),
    ("19698", "Santander de Quilichao", "Cauca", 3.0094, -76.4849),
    ("41551", "Pitalito", "Huila", 1.8537, -76.0507),
    ("41298", "Garzón", "Huila", 2.1959, -75.6278),
)


def _norm(texto: str) -> str:
    s = unicodedata.normalize("NFD", texto or "")
    return "".join(ch for ch in s if unicodedata.category(ch) != "Mn").lower().strip()


_INDICE = [
    (
        cod,
        mun,
        dep,
        lat,
        lng,
        f"{_norm(mun)} {_norm(dep)} {cod}",
    )
    for cod, mun, dep, lat, lng in MUNICIPIOS_COLOMBIA
]


def buscar_divipola(q: str = "", limit: int = 20) -> List[Dict[str, object]]:
    """Busca municipios colombianos por nombre, departamento o código DIVIPOLA."""
    nq = _norm(q)
    tope = max(1, min(100, int(limit)))
    if not nq:
        seleccion = _INDICE[:tope]
    else:
        exactos = []
        parciales = []
        for item in _INDICE:
            mun_n = _norm(item[1])
            if mun_n.startswith(nq) or item[0].startswith(nq):
                exactos.append(item)
            elif nq in item[5]:
                parciales.append(item)
        seleccion = (exactos + parciales)[:tope]

    return [
        {
            "codigo": cod,
            "municipio": mun,
            "departamento": dep,
            "etiqueta": f"{mun}, {dep}",
            "lat": lat,
            "lng": lng,
        }
        for cod, mun, dep, lat, lng, _ in seleccion
    ]
