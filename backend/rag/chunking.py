"""Limpieza y chunking con ids determinísticos (lo usa ingest.py).

Estrategia: se corta primero por SECCIONES (los títulos ## y ### de MDN) y después por PÁRRAFOS,
hasta `tamano` caracteres. Un bloque de código se trata como un párrafo: no se parte salvo que
no entre entero. Ningún chunk mezcla dos secciones ni empieza a mitad de palabra.
"""
import re
import unicodedata

from . import Chunk


def limpiar(texto: str) -> str:
    """Saca lo que no es contenido: la ficha técnica del principio y las marcas {{...}} del sitio de MDN."""
    texto = unicodedata.normalize("NFC", texto.replace("\r\n", "\n"))

    # Ficha del principio (entre dos líneas ---): solo queda el título, como encabezado "# Título"
    ficha = re.match(r"---\n(.*?)\n---\n", texto, flags=re.DOTALL)
    if ficha:
        titulo = re.search(r"^title: *(.+)$", ficha.group(1), flags=re.MULTILINE)
        encabezado = f"# {titulo.group(1).strip(chr(34))}\n" if titulo else ""
        texto = encabezado + texto[ficha.end():]

    # Botones de navegación, ejemplos interactivos y carteles: se borran
    texto = re.sub(r"\{\{(PreviousNext|Previous|Next|EmbedLiveSample|InteractiveExample|optional_inline)[^}]*\}\}", "", texto)
    texto = re.sub(r"<!-- cSpell.*?-->", "", texto)
    # Links {{jsxref("ruta", "texto")}} -> texto;  {{jsxref("Map")}} -> Map
    texto = re.sub(r'\{\{\w+\("[^"]*", *"([^"]+)"[^}]*\}\}', r"\1", texto)
    texto = re.sub(r'\{\{\w+\("([^"]*)"[^}]*\}\}', r"\1", texto)

    texto = re.sub(r"(?<=\S)[ \t]+", " ", texto)     # espacios repetidos, sin tocar la sangría del código
    texto = re.sub(r" +$", "", texto, flags=re.MULTILINE)
    return re.sub(r"\n{3,}", "\n\n", texto).strip()


def separar_en_secciones(texto: str) -> list[tuple[str, list[str]]]:
    """Devuelve [(sección, [bloques])]. Un bloque es un título, un párrafo o un bloque de código entero."""
    secciones = []
    ruta = {}              # títulos vigentes por nivel: {2: "Closure", 3: "Scoping"}
    bloques, actual = [], []
    en_codigo = False

    def cerrar_bloque():
        if actual:
            bloques.append("\n".join(actual))
            actual.clear()

    def cerrar_seccion():
        cerrar_bloque()
        if any(not b.startswith("#") for b in bloques):      # un título suelto, sin texto abajo, no es un chunk
            nombre = " > ".join(ruta[n] for n in sorted(ruta) if n > 1) or ruta.get(1, "")
            secciones.append((nombre, list(bloques)))
        bloques.clear()

    for linea in texto.split("\n"):
        if linea.lstrip().startswith("```"):
            en_codigo = not en_codigo
        titulo = None if en_codigo else re.match(r"(#{1,6}) (.+)", linea)
        if titulo:
            cerrar_seccion()
            nivel = len(titulo.group(1))
            ruta = {n: t for n, t in ruta.items() if n < nivel}      # un ## nuevo cierra los ### anteriores
            ruta[nivel] = titulo.group(2)
            bloques.append(linea)
        elif linea.strip() == "" and not en_codigo:
            cerrar_bloque()
        else:
            actual.append(linea)
    cerrar_seccion()
    return secciones


def partir_bloque(bloque: str, tamano: int) -> list[str]:
    """Parte un bloque que no entra entero: por líneas; si no hay, por oraciones; si no, por palabras."""
    if len(bloque) <= tamano:
        return [bloque]
    separador = "\n" if "\n" in bloque else " "
    pedazos = bloque.split("\n") if "\n" in bloque else re.split(r"(?<=[.!?]) ", bloque)
    if len(pedazos) == 1:
        pedazos = bloque.split(" ")
    if len(pedazos) == 1:
        return [bloque]                              # una sola "palabra" larguísima: queda entera

    partes, actual = [], ""
    for pedazo in pedazos:
        for p in partir_bloque(pedazo, tamano):      # un pedazo también puede ser demasiado largo
            if actual and len(actual) + 1 + len(p) > tamano:
                partes.append(actual)
                actual = p
            else:
                actual = actual + separador + p if actual else p
    partes.append(actual)
    return partes


def chunkear(documento: str, texto: str, tamano: int, solapamiento: int) -> list[Chunk]:
    """Separa un documento limpio en chunks. El id es documento + posición: closures-000, closures-001..."""
    chunks = []
    for seccion, bloques in separar_en_secciones(texto):
        piezas = [p for b in bloques for p in partir_bloque(b, tamano)]
        grupo = []
        grupos = [grupo]
        for pieza in piezas:
            if grupo and len("\n\n".join(grupo + [pieza])) > tamano:
                ultimo = grupo[-1]
                grupo = []
                grupos.append(grupo)
                # Solapamiento: el chunk nuevo repite el último párrafo del anterior, si es corto y entra
                if len(ultimo) <= solapamiento and len(ultimo) + 2 + len(pieza) <= tamano:
                    grupo.append(ultimo)
            grupo.append(pieza)
        for g in grupos:
                        contenido = re.sub(r"<[^>]*>", "", " ".join(p for p in g if not p.startswith("#")))
        if not re.search(r"\w", contenido):
                continue                             # solo un título o etiquetas HTML sueltas: no aporta nada                         # quedó el título solo: no aporta nada
        chunks.append(Chunk(chunk_id=f"{documento}-{len(chunks):03d}", texto="\n\n".join(g),
                                documento=documento, seccion=seccion))
    return chunks