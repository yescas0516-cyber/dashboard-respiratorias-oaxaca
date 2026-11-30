"""
Paso 1 del ETL: obtención de los datos abiertos de la DGE.

- Consulta los metadatos del archivo (petición HEAD).
- Descarga el ZIP y extrae el CSV a data/raw/.
- Guarda un registro de la descarga (data/raw/metadatos_descarga.json),
  útil para documentar QUÉ versión del archivo se usó.

Uso:  python 01_descargar.py
"""
import json
import zipfile
from datetime import datetime
from pathlib import Path

import requests

URL = (
    "https://datosabiertos.salud.gob.mx/gobmx/salud/datos_abiertos/"
    "datos_abiertos_influenza_covid19.zip"
)
RAW_DIR = Path("data/raw")
HEADERS = {"User-Agent": "Mozilla/5.0 (proyecto academico - ITO)"}


def main():
    RAW_DIR.mkdir(parents=True, exist_ok=True)

    # 1. Metadatos sin descargar el archivo completo
    head = requests.head(URL, headers=HEADERS, allow_redirects=True, timeout=60)
    meta = {
        "url": URL,
        "status": head.status_code,
        "last_modified": head.headers.get("Last-Modified"),
        "content_length_bytes": head.headers.get("Content-Length"),
        "fecha_consulta": datetime.now().isoformat(timespec="seconds"),
    }
    print("Metadatos:", json.dumps(meta, indent=2, ensure_ascii=False))
    if head.status_code != 200:
        raise SystemExit(f"La fuente respondió {head.status_code}; revisa la URL.")

    # 2. Descarga por partes (no carga todo en memoria)
    zip_path = RAW_DIR / "datos_abiertos_influenza_covid19.zip"
    with requests.get(URL, headers=HEADERS, stream=True, timeout=120) as r:
        r.raise_for_status()
        with open(zip_path, "wb") as f:
            for chunk in r.iter_content(chunk_size=1024 * 1024):
                f.write(chunk)
    print("ZIP guardado en", zip_path)

    # 3. Extraer el CSV
    with zipfile.ZipFile(zip_path) as z:
        csvs = [n for n in z.namelist() if n.lower().endswith(".csv")]
        if not csvs:
            raise SystemExit("El ZIP no contiene ningún .csv")
        z.extract(csvs[0], RAW_DIR)
        meta["csv"] = csvs[0]
        meta["csv_bytes"] = z.getinfo(csvs[0]).file_size
    print("CSV extraído:", RAW_DIR / csvs[0])

    # 4. Registro de la descarga
    (RAW_DIR / "metadatos_descarga.json").write_text(
        json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8"
    )


if __name__ == "__main__":
    main()
