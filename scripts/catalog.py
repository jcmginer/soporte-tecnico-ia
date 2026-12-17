"""Catálogo FICTICIO de TermoDemo: modelos, códigos de error y boletines.

Es la única fuente de verdad de los datos sintéticos: los manuales, los
boletines y las incidencias se generan a partir de aquí, así que los códigos
de las incidencias siempre existen en el manual de su modelo.
"""

from dataclasses import dataclass, field
from datetime import date

CATEGORIAS = (
    "encendido",
    "hidraulica",
    "sensores",
    "electronica",
    "humos",
    "gas",
    "refrigeracion",
    "compresor",
    "comunicaciones",
)
URGENCIAS = ("baja", "media", "alta")


@dataclass(frozen=True)  # ≈ un type readonly + constructor
class CodigoError:
    codigo: str
    titulo: str
    causa: str
    solucion: str
    categoria: str
    urgencia: str
    sintomas: tuple[str, ...]  # cómo lo describiría un cliente
    resoluciones: tuple[str, ...]  # cómo se cerró la incidencia en el histórico
    peso: int = 3  # frecuencia relativa en el histórico


@dataclass(frozen=True)
class Modelo:
    id: str  # slug para nombres de archivo
    nombre: str
    tipo: str  # "caldera" | "bomba_calor"
    prefijo_serie: str
    garantia_anios: int
    specs: dict[str, str]
    codigos: tuple[CodigoError, ...]
    peso: int  # proporción en el histórico


@dataclass(frozen=True)
class Boletin:
    id: str
    titulo: str
    fecha: date
    modelo_id: str
    codigos: tuple[str, ...]
    cuerpo: str  # Markdown
    resolucion: str  # texto que aparece en las incidencias afectadas
    # Rango de números de serie afectados por fecha de fabricación (AAMM), si aplica
    serie_desde: str | None = None
    serie_hasta: str | None = None


# ---------------------------------------------------------------------------
# Códigos comunes a las calderas de condensación TD-Condens
# ---------------------------------------------------------------------------
_C = CodigoError

CODIGOS_CALDERA: tuple[CodigoError, ...] = (
    _C("E01", "Fallo de encendido: no se detecta llama",
       "No llega gas al quemador (llave cerrada o contador sin suministro), electrodo de encendido sucio o desplazado, o válvula de gas que no abre.",
       "Comprobar que la llave de gas está abierta y que otros aparatos de gas funcionan. Rearmar como máximo dos veces. Si persiste, el técnico debe revisar el electrodo (distancia de 3 a 4 mm al quemador) y medir la presión de gas a la entrada (20 mbar en gas natural).",
       "encendido", "alta",
       ("la caldera no enciende, se oye un clic varias veces y luego se para",
        "no arranca la caldera y nos hemos quedado sin calefacción ni agua caliente",
        "intenta encenderse pero no prende la llama"),
       ("Llave de gas cerrada tras revisión del contador. Abierta y rearmada, funciona correctamente.",
        "Electrodo de encendido desplazado. Ajustado a 3,5 mm y limpiado. Encendido correcto.",
        "Presión de gas a la entrada baja (14 mbar). Avisada la distribuidora; tras su intervención la caldera enciende."),
       peso=6),
    _C("E02", "Presión de agua del circuito baja (inferior a 0,5 bar)",
       "Pérdida de agua del circuito de calefacción por purgado de radiadores, pequeña fuga o vaso de expansión descargado.",
       "Rellenar el circuito con la llave de llenado hasta 1,0-1,5 bar con la caldera fría (ver apartado 4.3). Si la presión vuelve a bajar en pocos días, el técnico debe buscar fugas y comprobar la precarga del vaso de expansión (1 bar).",
       "hidraulica", "media",
       ("la caldera se para y el manómetro marca casi cero",
        "la aguja de presión está muy baja y no calienta",
        "tengo que rellenar agua cada pocos días porque se queda sin presión"),
       ("Presión a 0,3 bar. Rellenado a 1,2 bar y explicado el procedimiento al cliente.",
        "Fuga en racor de radiador del dormitorio. Sustituida la junta y rellenado el circuito.",
        "Vaso de expansión sin precarga. Recargado a 1 bar; presión estable tras 48 h."),
       peso=8),
    _C("E03", "Pérdida de llama durante el funcionamiento",
       "Evacuación de humos parcialmente obstruida, presión de gas inestable o sonda de ionización sucia.",
       "Rearmar. Si se repite, el técnico debe comprobar la estanqueidad y el tiro del conducto de evacuación, limpiar la sonda de ionización y verificar la presión dinámica de gas.",
       "encendido", "media",
       ("se enciende pero al rato se apaga sola",
        "funciona un rato y luego se corta la llama",
        "se apaga a mitad de ducha y vuelve a encender"),
       ("Sonda de ionización con depósitos. Limpiada; funcionamiento estable.",
        "Terminal de evacuación parcialmente obstruido por nido. Limpiado."),
       peso=4),
    _C("E04", "Sobretemperatura: actuación del termostato de seguridad",
       "Temperatura del intercambiador superior a 105 °C por bomba de circulación bloqueada, aire en el circuito o válvulas de radiadores cerradas.",
       "No rearmar de forma repetida. Comprobar que hay radiadores con las llaves abiertas. El técnico debe desbloquear o sustituir la bomba de circulación y purgar el circuito antes de rearmar el termostato de seguridad.",
       "hidraulica", "alta",
       ("la caldera hace mucho ruido como si hirviera y se bloquea",
        "se calienta muchísimo la tubería y se para",
        "se oye como un hervor dentro y se apaga"),
       ("Bomba de circulación bloqueada. Desbloqueada y purgado el circuito.",
        "Bomba de circulación averiada. Sustituida."),
       peso=3),
    _C("E05", "Fallo de la sonda de impulsión (NTC1)",
       "Sonda de temperatura de impulsión abierta o en cortocircuito, o conector suelto.",
       "El técnico debe medir la resistencia de la sonda (10 kΩ a 25 °C) y revisar el conector. Sustituir la sonda si está fuera de rango.",
       "sensores", "media",
       ("la caldera no arranca y la pantalla parpadea",
        "no calienta nada y el display muestra un error que no conozco"),
       ("Sonda de impulsión en circuito abierto. Sustituida.",
        "Conector de la sonda oxidado. Limpiado y asegurado."),
       peso=3),
    _C("E06", "Fallo de la sonda de retorno (NTC2)",
       "Sonda de temperatura de retorno abierta o en cortocircuito.",
       "El técnico debe medir la resistencia de la sonda (10 kΩ a 25 °C) y sustituirla si está fuera de rango.",
       "sensores", "media",
       ("la calefacción va a ratos y la pantalla da error",
        "la caldera funciona raro, se para y arranca"),
       ("Sonda de retorno averiada. Sustituida.",),
       peso=2),
    _C("E07", "Fallo de la sonda de agua caliente sanitaria (ACS)",
       "Sonda de ACS dañada o con mal contacto.",
       "La calefacción puede seguir funcionando. El técnico debe comprobar la sonda de ACS y sustituirla si está fuera de rango.",
       "sensores", "baja",
       ("la calefacción va bien pero el agua caliente sale a veces fría y a veces quemando",
        "el agua del grifo no sale a temperatura estable"),
       ("Sonda de ACS fuera de rango. Sustituida.",),
       peso=3),
    _C("E08", "Fallo del presostato de humos",
       "Conducto de evacuación obstruido, tubo del presostato desconectado o presostato averiado.",
       "Apagar la caldera. El técnico debe revisar el conducto de evacuación y el tubo de silicona del presostato, y sustituir el presostato si no conmuta.",
       "humos", "alta",
       ("la caldera hace ruido de ventilador pero no enciende",
        "huele un poco raro cerca de la caldera y no arranca"),
       ("Tubo de silicona del presostato desconectado. Reconectado.",
        "Presostato averiado. Sustituido y comprobada la combustión."),
       peso=2),
    _C("E09", "Error de comunicación entre la placa electrónica y el display",
       "Cableado entre placa y display dañado, interferencias o fallo de la placa electrónica.",
       "Desconectar la caldera de la corriente 30 segundos y volver a conectar. Si persiste, el técnico debe revisar el cable plano entre placa y display y, en su caso, sustituir la placa.",
       "electronica", "media",
       ("la pantalla se queda en blanco o con rayas y la caldera no responde",
        "a veces se reinicia sola y el display se queda congelado"),
       ("Cable plano de display mal insertado. Reconectado.",
        "Placa electrónica averiada. Sustituida."),
       peso=3),
    _C("E10", "Circulación insuficiente: aire en el circuito",
       "Aire en el circuito hidráulico tras un llenado o una reparación, o purgador automático bloqueado.",
       "Purgar los radiadores y el purgador automático de la caldera siguiendo el apartado 4.3 y rellenar la presión. Si persiste, el técnico debe revisar la bomba y el purgador.",
       "hidraulica", "media",
       ("los radiadores hacen ruido de agua y la caldera se para",
        "se oyen burbujas en las tuberías y la calefacción no calienta bien"),
       ("Aire en el circuito. Purgados radiadores y caldera; presión ajustada a 1,3 bar.",
        "Purgador automático bloqueado. Sustituido."),
       peso=4),
    _C("E11", "Fallo del ventilador: velocidad fuera de rango",
       "Ventilador sucio, rodamiento desgastado o fallo de su control desde la placa.",
       "El técnico debe comprobar el ventilador, su cableado y la señal de control. Sustituir el ventilador si no alcanza la velocidad nominal.",
       "humos", "alta",
       ("el ventilador de la caldera hace un ruido fuerte y luego se para",
        "se oye un zumbido raro y la caldera da error"),
       ("Ventilador con rodamiento desgastado. Sustituido.",),
       peso=2),
    _C("E12", "Tensión de alimentación baja",
       "Tensión de red inferior a 190 V o mala conexión en la alimentación.",
       "Comprobar la instalación eléctrica de la vivienda. El técnico debe medir la tensión en la regleta de la caldera.",
       "electronica", "baja",
       ("cuando enciendo el horno la caldera se apaga",
        "la caldera se reinicia cuando hay mucho consumo de luz"),
       ("Tensión de red a 182 V. Recomendado al cliente revisar la instalación con su electricista.",),
       peso=1),
    _C("E13", "Condensados obstruidos: sifón lleno o desagüe helado",
       "Sifón de condensados sucio u obstruido, o tubo de desagüe exterior congelado en heladas.",
       "Si hiela, verter agua templada sobre el tubo de desagüe exterior. El técnico debe limpiar el sifón de condensados (apartado 4.2).",
       "humos", "media",
       ("con el frío de esta noche la caldera se ha parado y no vuelve a arrancar",
        "gotea agua por debajo de la caldera y se bloquea"),
       ("Tubo de condensados exterior congelado. Descongelado y recomendado aislarlo.",
        "Sifón de condensados obstruido. Limpiado."),
       peso=4),
    _C("E14", "Fallo de la válvula de gas",
       "La bobina de la válvula de gas no responde o la válvula no cierra correctamente.",
       "Cerrar la llave de gas y no volver a rearmar. El técnico debe comprobar la bobina y sustituir la válvula de gas.",
       "gas", "alta",
       ("la caldera da un error de gas y no vuelve a arrancar",
        "noto un ligero olor a gas cerca de la caldera y se ha bloqueado"),
       ("Válvula de gas averiada. Sustituida y comprobada la estanqueidad.",),
       peso=1),
    _C("E15", "Bloqueo por exceso de rearmes",
       "Se han realizado más de cinco rearmes en 15 minutos.",
       "Desconectar la alimentación eléctrica 1 minuto para desbloquear. Investigar la causa del error original antes de volver a rearmar.",
       "encendido", "media",
       ("he reiniciado muchas veces la caldera y ahora ya no me deja",
        "el botón de rearme ya no hace nada"),
       ("Bloqueo por rearmes repetidos tras E01. Resuelto el fallo de encendido y desbloqueada.",),
       peso=2),
    _C("E16", "Fallo de la sonda exterior",
       "Sonda exterior desconectada o dañada. La caldera pasa a funcionar a temperatura fija.",
       "La caldera sigue funcionando sin compensación climática. El técnico debe revisar el cableado de la sonda exterior.",
       "sensores", "baja",
       ("la caldera funciona pero muestra un aviso en la pantalla",
        "la calefacción calienta siempre igual aunque cambie el tiempo"),
       ("Cable de sonda exterior cortado durante obras en fachada. Reparado.",),
       peso=1),
    _C("E18", "Sin comunicación con el termostato OpenTherm",
       "Termostato desconectado, sin pilas o cableado de dos hilos interrumpido.",
       "Comprobar las pilas y la conexión del termostato. La caldera funciona en modo manual mientras tanto.",
       "comunicaciones", "baja",
       ("el termostato no hace caso a la caldera",
        "cambio la temperatura en el termostato y la caldera no reacciona"),
       ("Termostato sin pilas. Sustituidas.",
        "Cableado del termostato suelto en la regleta. Reapretado."),
       peso=3),
)

CODIGO_VALVULA_3V = _C(
    "E20", "Fallo de la válvula de tres vías",
    "El motor de la válvula de tres vías no conmuta entre calefacción y agua caliente.",
    "El técnico debe comprobar el motor de la válvula de tres vías y su cartucho, y sustituir el que falle.",
    "hidraulica", "media",
    ("cuando abro el grifo de agua caliente se calientan los radiadores",
     "o tengo calefacción o tengo agua caliente, pero no las dos cosas"),
    ("Motor de válvula de tres vías averiado. Sustituido.",
     "Cartucho de la válvula de tres vías agarrotado. Sustituido."),
    peso=3,
)

# ---------------------------------------------------------------------------
# Códigos de la bomba de calor aire-agua TD-Aero 9
# ---------------------------------------------------------------------------
CODIGOS_BOMBA: tuple[CodigoError, ...] = (
    _C("A01", "Alta presión en el circuito frigorífico",
       "Caudal de agua insuficiente en modo calor, batería exterior sucia en modo frío o exceso de carga de refrigerante.",
       "Comprobar que los filtros de agua están limpios y las válvulas abiertas. El técnico debe medir presiones y caudal y limpiar la batería exterior.",
       "refrigeracion", "alta",
       ("la bomba de calor se para a los pocos minutos de arrancar",
        "la máquina de fuera arranca y se corta enseguida"),
       ("Filtro de agua obstruido. Limpiado; presiones correctas.",
        "Batería exterior muy sucia. Limpiada."),
       peso=3),
    _C("A02", "Baja presión en el circuito frigorífico: posible fuga",
       "Falta de refrigerante por fuga, o válvula de expansión bloqueada.",
       "El técnico certificado debe localizar la fuga, repararla y recargar el refrigerante según la placa de características.",
       "refrigeracion", "alta",
       ("la bomba de calor funciona pero no calienta casi nada",
        "la unidad de fuera hace escarcha por todas partes y no calienta"),
       ("Fuga en abocardado de la unidad exterior. Reparada y recargado el refrigerante.",
        "Válvula de expansión electrónica bloqueada. Sustituida."),
       peso=2),
    _C("A03", "Temperatura de descarga del compresor excesiva",
       "Falta de refrigerante, sonda de descarga averiada o funcionamiento fuera de límites.",
       "El técnico debe comprobar la carga de refrigerante y la sonda de descarga.",
       "compresor", "alta",
       ("se para la máquina de fuera y en la pantalla sale un aviso del compresor",),
       ("Sonda de descarga averiada. Sustituida.",),
       peso=2),
    _C("A04", "Fallo del inverter del compresor",
       "Fallo del módulo inverter o del compresor, o sobreintensidad.",
       "Desconectar la alimentación 5 minutos y reconectar. Si persiste, el técnico debe diagnosticar el módulo inverter.",
       "compresor", "alta",
       ("la unidad exterior no arranca y hace un clic",
        "salta el diferencial cuando arranca la bomba de calor"),
       ("Módulo inverter averiado. Sustituido.",),
       peso=1),
    _C("A05", "Fallo del ventilador de la unidad exterior",
       "Motor del ventilador averiado u obstruido por hojas, nieve o hielo.",
       "Comprobar que nada bloquea el ventilador. El técnico debe revisar el motor y su conexión.",
       "refrigeracion", "media",
       ("el ventilador de la unidad de fuera no gira",
        "la máquina exterior hace ruido pero las aspas no se mueven"),
       ("Hojas acumuladas en la rejilla. Limpiada.",
        "Motor del ventilador exterior averiado. Sustituido."),
       peso=2),
    _C("A06", "Caudal de agua insuficiente (flujostato)",
       "Filtro de agua sucio, aire en el circuito o bomba de circulación averiada.",
       "Limpiar el filtro de agua y purgar el circuito (apartado 4.3). Si persiste, el técnico debe revisar la bomba de circulación.",
       "hidraulica", "media",
       ("la bomba de calor da error de agua y no arranca",
        "los suelos radiantes no calientan y la máquina se bloquea"),
       ("Filtro de agua sucio. Limpiado.",
        "Aire en el circuito de suelo radiante. Purgado."),
       peso=4),
    _C("A07", "Desescarche prolongado o fallo de desescarche",
       "Ciclos de desescarche demasiado largos o frecuentes por sonda de batería, firmware o condiciones de humedad extrema.",
       "Comprobar que la unidad exterior no está en una zona con acumulación de nieve. El técnico debe revisar la sonda de batería y la versión de firmware.",
       "refrigeracion", "media",
       ("la unidad exterior echa vapor muy a menudo y la casa no llega a calentarse",
        "está todo el rato haciendo desescarche y apenas calienta"),
       ("Sonda de batería fuera de rango. Sustituida.",),
       peso=3),
    _C("A08", "Fallo de la sonda de temperatura exterior",
       "Sonda exterior de la unidad dañada o desconectada.",
       "El técnico debe comprobar la sonda (10 kΩ a 25 °C) y sustituirla si está fuera de rango.",
       "sensores", "baja",
       ("la pantalla muestra una temperatura exterior absurda",),
       ("Sonda exterior dañada. Sustituida.",),
       peso=1),
    _C("A09", "Fallo de la sonda de impulsión de agua",
       "Sonda de impulsión de agua abierta o en cortocircuito.",
       "El técnico debe comprobar la sonda y sustituirla si está fuera de rango.",
       "sensores", "media",
       ("la bomba de calor no arranca y el panel da un error",),
       ("Sonda de impulsión averiada. Sustituida.",),
       peso=2),
    _C("A10", "Fallo de la sonda de la batería exterior",
       "Sonda de la batería (evaporador) dañada o desplazada.",
       "El técnico debe recolocar o sustituir la sonda de la batería exterior.",
       "sensores", "media",
       ("se forma mucho hielo en la máquina de fuera",),
       ("Sonda de batería desplazada. Recolocada con abrazadera.",),
       peso=2),
    _C("A11", "Error de comunicación entre unidad interior y exterior",
       "Cable de comunicación dañado, mal conectado o con interferencias.",
       "Desconectar ambas unidades 1 minuto y reconectar. El técnico debe revisar el cable de comunicación y su apantallamiento.",
       "comunicaciones", "alta",
       ("el panel de dentro no ve la máquina de fuera",
        "se ha ido la luz y desde entonces la bomba de calor no funciona"),
       ("Cable de comunicación dañado por roedores. Sustituido.",
        "Borne de comunicación flojo. Reapretado."),
       peso=3),
    _C("A12", "Protección antihielo activada",
       "Temperatura del agua inferior a 4 °C con la máquina parada.",
       "No desconectar la alimentación en invierno. Comprobar que la bomba de circulación funciona. El técnico debe revisar el circuito si la protección se activa a menudo.",
       "hidraulica", "media",
       ("con las heladas la bomba de calor se ha bloqueado",),
       ("Máquina desconectada de la corriente durante una ausencia. Reconectada y explicado el antihielo.",),
       peso=2),
    _C("A13", "Presión de agua del circuito baja",
       "Pérdida de agua del circuito o vaso de expansión descargado.",
       "Rellenar el circuito hasta 1,5 bar (apartado 4.3). Si vuelve a bajar, el técnico debe buscar fugas.",
       "hidraulica", "media",
       ("la presión del agua está muy baja y la bomba de calor no arranca",),
       ("Presión a 0,4 bar. Rellenada a 1,5 bar.",
        "Fuga en colector de suelo radiante. Reparada."),
       peso=4),
    _C("A14", "Fallo de la resistencia eléctrica de apoyo",
       "Resistencia de apoyo fundida o su térmico de seguridad disparado.",
       "La bomba de calor sigue funcionando sin apoyo. El técnico debe comprobar la resistencia y su térmico.",
       "electronica", "baja",
       ("cuando hace mucho frío no llega a calentar la casa",),
       ("Térmico de seguridad de la resistencia disparado. Rearmado.",),
       peso=1),
    _C("A15", "Tensión de alimentación fuera de rango",
       "Tensión de red inferior a 198 V o superior a 253 V.",
       "Comprobar la instalación eléctrica. El técnico debe medir la tensión en bornes.",
       "electronica", "media",
       ("la bomba de calor se apaga cuando funciona la placa de inducción",),
       ("Tensión de red baja en horas punta. Recomendado revisar la potencia contratada.",),
       peso=1),
    _C("A16", "Ciclo antilegionela no completado",
       "El depósito de ACS no alcanza 60 °C en el ciclo semanal: resistencia del depósito o sonda de ACS averiada.",
       "El técnico debe comprobar la resistencia del depósito y la sonda de ACS.",
       "sensores", "baja",
       ("me sale un aviso de legionela en el panel",
        "el agua caliente del depósito no pasa de tibia"),
       ("Resistencia del depósito de ACS averiada. Sustituida.",),
       peso=2),
)

# ---------------------------------------------------------------------------
# Modelos
# ---------------------------------------------------------------------------
MODELOS: tuple[Modelo, ...] = (
    Modelo(
        id="td-condens-24",
        nombre="TD-Condens 24",
        tipo="caldera",
        prefijo_serie="C24",
        garantia_anios=2,
        specs={
            "Tipo": "Caldera mixta de condensación a gas natural / propano",
            "Potencia útil calefacción": "4,8 - 24 kW",
            "Caudal ACS (ΔT 25 °C)": "13,8 l/min",
            "Presión de trabajo del circuito": "1,0 - 1,5 bar",
            "Alimentación eléctrica": "230 V / 50 Hz",
            "Evacuación": "Concéntrica 60/100 mm",
        },
        codigos=CODIGOS_CALDERA,
        peso=45,
    ),
    Modelo(
        id="td-condens-30",
        nombre="TD-Condens 30",
        tipo="caldera",
        prefijo_serie="C30",
        garantia_anios=2,
        specs={
            "Tipo": "Caldera mixta de condensación a gas natural / propano",
            "Potencia útil calefacción": "6,1 - 30 kW",
            "Caudal ACS (ΔT 25 °C)": "17,2 l/min",
            "Presión de trabajo del circuito": "1,0 - 1,5 bar",
            "Alimentación eléctrica": "230 V / 50 Hz",
            "Evacuación": "Concéntrica 60/100 mm o doble 80/80 mm",
        },
        codigos=CODIGOS_CALDERA + (CODIGO_VALVULA_3V,),
        peso=30,
    ),
    Modelo(
        id="td-aero-9",
        nombre="TD-Aero 9",
        tipo="bomba_calor",
        prefijo_serie="A09",
        garantia_anios=3,
        specs={
            "Tipo": "Bomba de calor aire-agua monobloc con depósito ACS de 200 l",
            "Potencia calorífica (A7/W35)": "9 kW",
            "COP (A7/W35)": "4,6",
            "Refrigerante": "R290",
            "Presión de trabajo del circuito": "1,5 - 2,0 bar",
            "Alimentación eléctrica": "230 V / 50 Hz",
        },
        codigos=CODIGOS_BOMBA,
        peso=25,
    ),
)

MODELOS_POR_ID = {m.id: m for m in MODELOS}

# ---------------------------------------------------------------------------
# Boletines técnicos internos (solo rol ingeniería)
# ---------------------------------------------------------------------------
BOLETINES: tuple[Boletin, ...] = (
    Boletin(
        id="BT-2025-01",
        titulo="Placas electrónicas del lote PB-07 con error E09 intermitente",
        fecha=date(2025, 3, 3),
        modelo_id="td-condens-24",
        codigos=("E09",),
        serie_desde="2405",
        serie_hasta="2408",
        resolucion="Placa del lote PB-07 afectada (BT-2025-01). Sustituida por placa revisión C sin cargo.",
        cuerpo="""\
## Equipos afectados

Calderas TD-Condens 24 con número de serie fabricadas entre mayo y agosto de 2024
(números de serie `C24-2405-*` a `C24-2408-*`), que montan placas electrónicas del lote PB-07.

## Síntoma

Error **E09** intermitente (comunicación entre placa y display), a veces con reinicios
espontáneos de la caldera. El fallo aparece con más frecuencia con temperaturas ambiente
altas en el armario de la caldera.

## Causa

Soldadura defectuosa en el conector del cable plano del display en las placas del lote PB-07.

## Actuación

1. Confirmar el número de serie en la placa de características.
2. No reparar la soldadura en campo: sustituir la placa por la revisión C (referencia interna PB-07C).
3. La sustitución se hace **sin cargo para el cliente aunque el equipo esté fuera de garantía**.
4. Registrar la incidencia con la referencia BT-2025-01.

> Información interna. No comunicar al cliente la causa del defecto ni el número de lote.
""",
    ),
    Boletin(
        id="BT-2025-02",
        titulo="Nuevo procedimiento de purga en la puesta en marcha de TD-Condens 30",
        fecha=date(2025, 6, 16),
        modelo_id="td-condens-30",
        codigos=("E10", "E02"),
        resolucion="Purga incompleta en la puesta en marcha. Aplicado el procedimiento de purga de BT-2025-02.",
        cuerpo="""\
## Equipos afectados

Todas las calderas TD-Condens 30 durante los tres primeros meses tras la instalación.

## Síntoma

Errores **E10** (circulación insuficiente) y **E02** (presión baja) repetidos en las primeras
semanas, por aire atrapado en el intercambiador que el procedimiento del manual no elimina.

## Actuación

Sustituye al apartado 4.3 del manual en la puesta en marcha:

1. Activar el modo purga desde el menú de servicio (parámetro P07 = 1) durante 10 minutos.
2. Durante el modo purga, abrir el purgador manual del intercambiador dos veces.
3. Rellenar a 1,5 bar (en lugar de 1,2 bar) y volver a comprobar a las 48 horas.
4. Registrar la incidencia con la referencia BT-2025-02.

> Información interna. El parámetro P07 es de nivel técnico y no debe comunicarse al cliente.
""",
    ),
    Boletin(
        id="BT-2026-01",
        titulo="Desescarches excesivos en TD-Aero 9 con firmware 1.4.0 a 1.4.2",
        fecha=date(2026, 1, 12),
        modelo_id="td-aero-9",
        codigos=("A07",),
        resolucion="Firmware 1.4.1 afectado (BT-2026-01). Actualizado a 1.4.3; ciclos de desescarche normales.",
        cuerpo="""\
## Equipos afectados

Bombas de calor TD-Aero 9 con firmware de la unidad exterior entre 1.4.0 y 1.4.2.

## Síntoma

Error **A07** o ciclos de desescarche cada pocos minutos con temperaturas exteriores entre
0 °C y 5 °C y humedad alta, con pérdida notable de confort.

## Causa

Umbral de inicio de desescarche mal calibrado en esas versiones de firmware.

## Actuación

1. Consultar la versión de firmware en el menú de servicio, apartado Información.
2. Actualizar a la versión 1.4.3 con la herramienta de servicio por USB.
3. No sustituir la sonda de batería salvo que esté fuera de rango después de actualizar.
4. Registrar la incidencia con la referencia BT-2026-01.

> Información interna. Uso exclusivo del servicio técnico.
""",
    ),
)
