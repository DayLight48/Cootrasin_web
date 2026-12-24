"""Guarda el sitio como archivos en sitio/, para publicarlo sin servidor: python exportar.py"""
import shutil
from pathlib import Path

from main import app


def exportar(destino):
    shutil.copytree(app.static_folder, destino / 'static', dirs_exist_ok=True)
    for regla in app.url_map.iter_rules():
        if regla.arguments:  # rutas de archivos, como /static/<nombre>: ya están copiados
            continue
        respuesta = app.test_client().get(regla.rule)
        if respuesta.status_code != 200:
            raise SystemExit(f'{regla.rule} respondió {respuesta.status_code}: no se publica')
        pagina = destino / regla.rule.strip('/') / 'index.html'
        pagina.parent.mkdir(parents=True, exist_ok=True)
        pagina.write_bytes(respuesta.data)


if __name__ == '__main__':
    exportar(Path('sitio'))
