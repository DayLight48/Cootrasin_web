"""El sitio estático que publica Render: las mismas páginas que Flask y ningún enlace roto."""
import re

import pytest

from exportar import exportar
from main import app


def test_mismas_paginas_y_ningun_enlace_roto(tmp_path):
    exportar(tmp_path)
    cliente = app.test_client()
    for ruta in ('/', '/quienes_somos', '/servicios'):
        html = (tmp_path / ruta[1:] / 'index.html').read_bytes()
        assert html == cliente.get(ruta).data
        for enlace in re.findall(r'(?:href|src)="/([^"#?]*)"', html.decode()):
            archivo = tmp_path / enlace
            assert archivo.is_file() or (archivo / 'index.html').is_file(), f'{ruta} enlaza a /{enlace}'


def test_si_una_pagina_falla_no_se_publica(tmp_path, monkeypatch):
    monkeypatch.setitem(app.view_functions, 'servicios', lambda: ('', 500))
    with pytest.raises(SystemExit, match='/servicios'):
        exportar(tmp_path)
