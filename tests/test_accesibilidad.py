"""Accesibilidad de la página, probada en un navegador real.

Instalar:  uv pip install -r requirements-dev.txt
Ejecutar:  python -m pytest tests
Usa el Chrome ya instalado en el equipo, sin descargar otro navegador.
"""
import threading

import pytest
from axe_playwright_python.sync_playwright import Axe
from playwright.sync_api import expect, sync_playwright
from werkzeug.serving import make_server

from main import app

RUTAS = ['/', '/quienes_somos', '/servicios']
CLARO, OSCURO = 'rgb(255, 255, 255)', 'rgb(17, 17, 17)'


@pytest.fixture(scope='session')
def sitio():
    servidor = make_server('127.0.0.1', 0, app, threaded=True)
    threading.Thread(target=servidor.serve_forever, daemon=True).start()
    yield f'http://127.0.0.1:{servidor.server_port}'
    servidor.shutdown()


@pytest.fixture(scope='session')
def navegador():
    with sync_playwright() as p:
        chrome = p.chromium.launch(channel='chrome')
        yield chrome
        chrome.close()


@pytest.fixture
def abrir(navegador, sitio):
    """Abre una ruta en una ventana limpia. Falla con errores de JavaScript, archivos rotos o peticiones a otros servidores."""
    contextos, errores = [], []

    def _abrir(ruta='/', ancho=390, alto=844, script=None, **opciones):
        contexto = navegador.new_context(viewport={'width': ancho, 'height': alto}, base_url=sitio, **opciones)
        contextos.append(contexto)
        pagina = contexto.new_page()
        pagina.on('pageerror', lambda e: errores.append(str(e)))
        pagina.on('response', lambda r: r.status < 400 or errores.append(f'{r.status} {r.url}'))
        pagina.on('request', lambda r: r.url.startswith(sitio) or errores.append(f'otro servidor: {r.url}'))
        if script:
            pagina.add_init_script(script)
        pagina.goto(ruta)
        return pagina

    yield _abrir
    for contexto in contextos:
        contexto.close()
    assert not errores


# --- Estructura: lo que anuncia un lector de pantalla ---

@pytest.mark.parametrize('ruta, titulo, menu', [
    ('/', 'Página Principal - COOTRASIN', 'Página principal'),
    ('/quienes_somos', '¿Quiénes Somos? - COOTRASIN', '¿Quiénes somos?'),
    ('/servicios', 'Servicios - COOTRASIN', 'Servicios'),
])
def test_estructura(abrir, ruta, titulo, menu):
    p = abrir(ruta)
    assert p.title() == titulo
    assert p.locator('html').get_attribute('lang') == 'es'
    assert p.get_by_role('main').count() == 1

    niveles = p.eval_on_selector_all('h1, h2, h3, h4, h5, h6', 'hs => hs.map(h => +h.tagName[1])')
    assert niveles[0] == 1 and niveles.count(1) == 1, niveles
    assert all(siguiente - anterior <= 1 for anterior, siguiente in zip(niveles, niveles[1:])), niveles

    actual = p.get_by_role('navigation', name='Menú').locator('[aria-current=page]')
    assert actual.all_inner_texts() == [menu]


def test_servicios_es_una_lista_real(abrir):
    servicios = abrir('/servicios').get_by_role('main').get_by_role('listitem').all_inner_texts()
    assert len(servicios) == 17
    assert not [s for s in servicios if s.startswith('-')]


def test_enlaces_de_contacto(abrir):
    p = abrir('/servicios')
    assert p.get_by_role('link', name='+57 301 6692885').get_attribute('href') == 'tel:+573016692885'
    whatsapp = p.get_by_role('link', name='Whatsapp').get_attribute('href')
    assert 'phone=573016692885' in whatsapp
    assert 'fbclid' not in whatsapp  # identificador de rastreo de Facebook
    assert p.locator('a[href="#"]').count() == 0  # enlaces que no llevan a nada


# --- Teclado ---

FOCO = '''() => {
  const e = document.activeElement;
  if (!e || e === document.body) return null;
  const r = e.getBoundingClientRect(), s = getComputedStyle(e);
  const encima = document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2);
  return {
    nombre: e.getAttribute('aria-label') || e.innerText,
    seVe: e.contains(encima) && r.top >= 8 && r.bottom + 8 <= innerHeight,  // con su anillo de 8 px
    contorno: s.outlineStyle === 'none' ? 0 : parseFloat(s.outlineWidth),
    alto: Math.round(r.height),
  };
}'''


@pytest.mark.parametrize('ruta', RUTAS)
def test_saltar_al_contenido(abrir, ruta):
    p = abrir(ruta)
    p.keyboard.press('Tab')
    saltar = p.get_by_role('link', name='Saltar al contenido principal')
    expect(saltar).to_be_focused()
    expect(saltar).to_be_in_viewport(ratio=1)
    p.keyboard.press('Enter')
    expect(p.get_by_role('main')).to_be_focused()


@pytest.mark.parametrize('ancho', [390, 1440])
@pytest.mark.parametrize('ruta', RUTAS)
def test_teclado_recorre_todo_a_la_vista(abrir, ruta, ancho):
    p = abrir(ruta, ancho)
    recorrido = []
    for _ in range(40):
        p.keyboard.press('Tab')
        foco = p.evaluate(FOCO)
        if foco is None:
            break
        recorrido.append(foco)
    else:
        pytest.fail(f'El teclado queda atrapado: {recorrido[-5:]}')

    nombres = [f['nombre'] for f in recorrido]
    assert nombres[:1] + nombres[-1:] == ['Saltar al contenido principal', '+57 301 6692885'], nombres
    assert [f for f in recorrido if not f['seVe']] == []
    assert [f for f in recorrido if f['contorno'] < 3] == []
    assert [f for f in recorrido if f['alto'] < 44] == []
    assert [f for f in recorrido if not f['nombre'].strip()] == []


@pytest.mark.parametrize('ruta', RUTAS)
def test_sin_javascript(abrir, ruta):
    p = abrir(ruta, java_script_enabled=False)
    expect(p.get_by_role('heading', level=1)).to_be_visible()
    expect(p.get_by_role('button')).to_have_count(0)  # sin JavaScript no harían nada
    p.get_by_role('navigation', name='Menú').get_by_role('link', name='Servicios').click()
    assert p.title() == 'Servicios - COOTRASIN'


# --- Diseño ---

# AA de WCAG 2.2, buenas prácticas y, por ser para baja visión, el contraste AAA (7:1).
NORMAS = ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa', 'wcag2aaa', 'best-practice']


@pytest.mark.parametrize('ancho', [390, 1440])
@pytest.mark.parametrize('tema, fondo', [('light', CLARO), ('dark', OSCURO)])
@pytest.mark.parametrize('ruta', RUTAS)
def test_axe(abrir, ruta, tema, fondo, ancho):
    p = abrir(ruta, ancho, color_scheme=tema)
    assert p.evaluate('getComputedStyle(document.body).backgroundColor') == fondo
    resultado = Axe().run(p, options={'runOnly': NORMAS, 'resultTypes': ['violations']})
    assert resultado.violations_count == 0, resultado.generate_report()


def letra(pagina):
    return pagina.evaluate('parseFloat(getComputedStyle(document.documentElement).fontSize)')


@pytest.mark.parametrize('ruta', RUTAS)
def test_sin_desborde_con_letra_al_doble(abrir, ruta):
    p = abrir(ruta, 320)
    base = letra(p)
    assert base >= 20  # como ONCE; INCI usa 19
    p.add_style_tag(content=f'html {{ font-size: {base * 2}px !important }}')
    assert p.evaluate('document.documentElement.scrollWidth') <= 320


# --- Tamaño de letra y contraste ---

# Guarda cómo estaba la página en el instante en que aparece <body>, antes de pintarlo.
AL_PINTAR = """new MutationObserver((_, o) => {
  if (!document.body) return;
  const s = getComputedStyle(document.documentElement);
  window.alPintar = [parseFloat(s.fontSize), s.colorScheme];
  o.disconnect();
}).observe(document, {childList: true, subtree: true})"""


def test_letra_se_anuncia_y_se_recuerda(abrir):
    p = abrir(script=AL_PINTAR)
    normal = letra(p)
    mas = p.get_by_role('button', name='Aumentar letra')
    expect(p.get_by_role('button', name='Reducir letra')).to_have_attribute('aria-disabled', 'true')
    for nivel in (125, 150, 175, 200, 200):
        mas.press('Enter')
        expect(p.get_by_role('status').filter(has_text=f'{nivel} %')).to_be_visible()
    assert letra(p) == normal * 2
    expect(mas).to_have_attribute('aria-disabled', 'true')
    expect(mas).to_be_focused()  # con disabled, el teclado perdería su lugar

    p.get_by_role('link', name='Servicios').click()
    p.wait_for_url('**/servicios')
    assert p.evaluate('alPintar[0]') == normal * 2
    p.get_by_role('button', name='Reducir letra').press('Enter')
    assert letra(p) == normal * 1.75


@pytest.mark.parametrize('sistema, elegido, fondo', [('light', 'dark', OSCURO), ('dark', 'light', CLARO)])
def test_contraste_se_recuerda(abrir, sistema, elegido, fondo):
    p = abrir(script=AL_PINTAR, color_scheme=sistema)
    contraste = p.get_by_role('button', name='Contraste')
    expect(contraste).to_have_attribute('aria-pressed', 'true' if sistema == 'dark' else 'false')
    contraste.press('Enter')
    expect(contraste).to_have_attribute('aria-pressed', 'true' if elegido == 'dark' else 'false')
    expect(p.locator('body')).to_have_css('background-color', fondo)

    p.get_by_role('link', name='Servicios').click()
    p.wait_for_url('**/servicios')
    assert p.evaluate('alPintar[1]') == elegido
    expect(p.locator('body')).to_have_css('background-color', fondo)


def test_contraste_sigue_al_sistema_mientras_no_se_elija(abrir):
    p = abrir(color_scheme='light')
    p.emulate_media(color_scheme='dark')
    expect(p.get_by_role('button', name='Contraste')).to_have_attribute('aria-pressed', 'true')


SIN_ALMACENAMIENTO = """Object.defineProperty(window, 'localStorage', {
  get() { throw new DOMException('bloqueado', 'SecurityError') }
})"""


def test_sin_almacenamiento(abrir):
    p = abrir(script=SIN_ALMACENAMIENTO)
    normal = letra(p)
    p.get_by_role('button', name='Aumentar letra').click()
    p.get_by_role('button', name='Contraste').click()
    assert letra(p) == normal * 1.25
    expect(p.locator('body')).to_have_css('background-color', OSCURO)
