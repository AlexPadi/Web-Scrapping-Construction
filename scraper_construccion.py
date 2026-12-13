import csv
import re
import time
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser

import requests
from bs4 import BeautifulSoup
from ddgs import DDGS

# ---------- Configuración ----------
CONSULTAS = [ #las frases que se buscan
    "empresa de construcción Quito",
    "constructora reformas integrales",
    "empresa de obras y rehabilitación",
    "contratista de construcción",
]
RESULTADOS_POR_CONSULTA = 15 #límite para no tardar horas ni saturar el buscador
PAUSA_SEGUNDOS = 2          # espera entre peticiones
SALIDA = "empresas_construccion.csv"
USER_AGENT = "Mozilla/5.0 (compatible; ScraperConstruccion/1.0)" #identifica el programa ante el servidor
HEADERS = {"User-Agent": USER_AGENT}

# Dominios que no son webs propias de empresas
EXCLUIR = {
    "facebook.com", "instagram.com", "linkedin.com", "youtube.com",
    "twitter.com", "x.com", "wikipedia.org", "paginasamarillas.es",
    "habitissimo.es", "cronoshare.com", "milanuncios.com", "infojobs.net",
}
#expresiones regulares para detectar emails y teléfonos en el texto.
EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
TEL_RE = re.compile(r"(?:\+34[\s.-]?)?[6-9]\d{2}[\s.-]?\d{3}[\s.-]?\d{3}")


def dominio(url: str) -> str:
    return urlparse(url).netloc.lower().removeprefix("www.")#Extrae el dominio limpio sin www. 

#Busca en DuckDuckGo y devuelve una URL por dominio.
def buscar_urls() -> list[str]:
    vistos, urls = set(), []
    with DDGS() as ddgs:
        for consulta in CONSULTAS:
            try:
                resultados = ddgs.text(consulta, max_results=RESULTADOS_POR_CONSULTA)
            except Exception as e:
                print(f"[!] Error buscando '{consulta}': {e}")
                continue
            for r in resultados:
                url = r.get("href", "")
                d = dominio(url)
                if d and d not in vistos and not any(d.endswith(x) for x in EXCLUIR):
                    vistos.add(d)
                    urls.append(url)
            time.sleep(PAUSA_SEGUNDOS)
    return urls

#Busca y lee el robots.txt del sitio y comprueba si tiene permiso para rastrearlo.
def permitido(url: str) -> bool:
   
    p = urlparse(url)
    rp = RobotFileParser()
    try:
        rp.set_url(f"{p.scheme}://{p.netloc}/robots.txt")
        rp.read()
        return rp.can_fetch(USER_AGENT, url)
    except Exception:
        return True

#Hace la petición y devuelve el HTML ya parseado con BeautifulSoup.
def descargar(url: str) -> BeautifulSoup | None:
    try:
        r = requests.get(url, headers=HEADERS, timeout=10)
        r.raise_for_status()
        return BeautifulSoup(r.text, "html.parser")
    
    except requests.RequestException  as e:
        print(f"[!] Error descargando {url}: {e}")
        return None

#busca primero en enlaces mailto: y tel: y luego en el texto visible con las regex
def extraer_contacto(soup: BeautifulSoup) -> tuple[set, set]:
    emails, telefonos = set(), set()
    for a in soup.find_all("a", href=True):
        h = a["href"]
        if h.startswith("mailto:"):
            emails.add(h[7:].split("?")[0].strip())
        elif h.startswith("tel:"):
            telefonos.add(h[4:].strip())
    texto = soup.get_text(" ", strip=True)
    emails.update(EMAIL_RE.findall(texto))
    telefonos.update(TEL_RE.findall(texto))
    return emails, telefonos

#Localiza enlaces de contacto, extrae las rutas relativas y con urljoin convierte rutas relativas (/contacto) en URLs completas.
def enlace_contacto(soup: BeautifulSoup, base: str) -> str | None:
    for a in soup.find_all("a", href=True):
        if "contact" in a["href"].lower() or "contact" in a.get_text().lower():
            return urljoin(base, a["href"])
    return None

#Imlementa las funciones para obetner la información de las paginas web
def analizar(url: str) -> dict | None:
    if not permitido(url):
        print(f"[-] robots.txt no permite: {url}")
        return None
    soup = descargar(url)
    if soup is None:
        return None

    emails, telefonos = extraer_contacto(soup)
    url_contacto = enlace_contacto(soup, url)
    if url_contacto and permitido(url_contacto):
        time.sleep(PAUSA_SEGUNDOS)
        soup_c = descargar(url_contacto)
        if soup_c:
            e2, t2 = extraer_contacto(soup_c)
            emails |= e2
            telefonos |= t2

    meta = soup.find("meta", attrs={"name": "description"})
    return {
        "nombre": soup.title.get_text(strip=True) if soup.title else "",
        "url": url,
        "descripcion": meta.get("content", "").strip() if meta else "",
        "emails": "; ".join(sorted(emails)),
        "telefonos": "; ".join(sorted(telefonos)),
    }

#ejecuta el flujo completo y escribe el CSV
def main():
    print("Buscando webs...")
    urls = buscar_urls()
    print(f"{len(urls)} dominios encontrados.\n")

    filas = []
    for i, url in enumerate(urls, 1):
        print(f"[{i}/{len(urls)}] {url}")
        datos = analizar(url)
        if datos:
            filas.append(datos)
        time.sleep(PAUSA_SEGUNDOS)

    with open(SALIDA, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(
            f, fieldnames=["nombre", "url", "descripcion", "emails", "telefonos"]
        )
        w.writeheader()
        w.writerows(filas)
    print(f"\nListo: {len(filas)} empresas guardadas en {SALIDA}")


if __name__ == "__main__":
    main()
