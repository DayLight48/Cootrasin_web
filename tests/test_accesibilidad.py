"""Accesibilidad de la página, probada en un navegador real.

Instalar:  uv pip install -r requirements-dev.txt
Ejecutar:  python -m pytest tests
Usa el Chrome ya instalado en el equipo, sin descargar otro navegador.
"""
import json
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
        # Playwright apaga la memoria del botón Atrás y esconde la barra de scroll; en la vida real están.
        chrome = p.chromium.launch(channel='chrome', ignore_default_args=['--disable-back-forward-cache', '--hide-scrollbars'])
        yield chrome
        chrome.close()


@pytest.fixture
def abrir(navegador, sitio):
    """Abre una ruta en una ventana limpia. Falla con errores de JavaScript, archivos rotos o peticiones a otros servidores."""
    contextos, errores = [], []

    def _abrir(ruta='/', ancho=390, alto=844, script=None, **opciones):
        contexto = navegador.new_context(
            viewport={'width': ancho, 'height': alto}, is_mobile=ancho < 500, base_url=sitio, **opciones)
        contexto.set_default_timeout(5000)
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
    assert p.request.get(p.locator('link[rel=icon]').get_attribute('href')).ok  # sin él, cada visita deja un 404

    niveles = p.eval_on_selector_all('h1, h2, h3, h4, h5, h6', 'hs => hs.map(h => +h.tagName[1])')
    assert niveles[0] == 1 and niveles.count(1) == 1, niveles
    assert all(siguiente - anterior <= 1 for anterior, siguiente in zip(niveles, niveles[1:])), niveles

    actual = p.get_by_role('navigation', name='Menú').locator('[aria-current=page]')
    assert actual.all_inner_texts() == [menu]


def test_servicios_es_una_lista_real(abrir):
    servicios = abrir('/servicios').get_by_role('main').get_by_role('listitem').all_inner_texts()
    assert servicios and not [s for s in servicios if s.startswith('-')]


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
  const destapado = [r.top + 1, r.bottom - 1].every(y => e.contains(document.elementFromPoint(r.x + r.width / 2, y)));
  return {
    nombre: e.getAttribute('aria-label') || e.innerText,
    seVe: destapado && r.top >= 8 && r.bottom + 8 <= innerHeight,  // con su anillo de 8 px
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


def recorrer(pagina, tecla):
    recorrido = []
    for _ in range(40):
        pagina.keyboard.press(tecla)
        foco = pagina.evaluate(FOCO)
        if foco is None or recorrido and foco['nombre'] == recorrido[0]['nombre']:  # salió, o empezó otra vuelta
            return recorrido
        recorrido.append(foco)
    pytest.fail(f'El teclado queda atrapado: {recorrido[-5:]}')


@pytest.mark.parametrize('ancho, porcentaje', [(390, 100), (390, 200), (1440, 100)])
@pytest.mark.parametrize('ruta', RUTAS)
def test_teclado_recorre_todo_a_la_vista(abrir, ruta, ancho, porcentaje):
    p = abrir(ruta, ancho, script=f"localStorage.setItem('letra', {porcentaje})")
    ida, vuelta = recorrer(p, 'Tab'), recorrer(p, 'Shift+Tab')
    nombres = [f['nombre'] for f in ida]
    assert nombres[:1] + nombres[-1:] == ['Saltar al contenido principal', '+57 301 6692885'], nombres
    assert [f['nombre'] for f in vuelta] == nombres[::-1]
    assert [f for f in ida + vuelta if not f['seVe']] == []
    assert [f for f in ida + vuelta if f['contorno'] < 3] == []
    assert [f for f in ida + vuelta if f['alto'] < 44] == []
    assert [f for f in ida + vuelta if not f['nombre'].strip()] == []


@pytest.mark.parametrize('ruta', RUTAS)
def test_sin_javascript(abrir, ruta):
    p = abrir(ruta, java_script_enabled=False)
    expect(p.get_by_role('heading', level=1)).to_be_visible()
    expect(p.get_by_role('button').or_(p.get_by_role('combobox'))).to_have_count(0)  # sin JavaScript no harían nada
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


def test_navegador_anterior_a_2024(abrir):
    """Sin light-dark() se pierde el amarillo, pero los botones siguen pareciendo botones."""
    def sin_light_dark(ruta):
        respuesta = ruta.fetch()
        ruta.fulfill(response=respuesta, body=respuesta.text().replace('light-dark(', 'no-existe('))

    p = abrir('/servicios')
    p.route('**/main.css', sin_light_dark)
    p.reload()
    expect(p.get_by_role('link', name='Whatsapp')).to_have_css('border-top', '3px solid rgb(0, 0, 0)')


def letra(pagina):
    return pagina.evaluate('parseFloat(getComputedStyle(document.documentElement).fontSize)')


@pytest.mark.parametrize('ruta', RUTAS)
def test_sin_desborde_con_letra_al_doble(abrir, ruta):
    p = abrir(ruta, 320)
    base = letra(p)
    assert base >= 20  # como ONCE; INCI usa 19
    p.add_style_tag(content=f'html {{ font-size: {base * 2}px !important }}')
    assert p.evaluate('document.documentElement.scrollWidth') <= 320


PALABRAS_PARTIDAS = r"""() => {
  const partidas = [], paseo = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  while (paseo.nextNode()) {
    for (const palabra of paseo.currentNode.data.matchAll(/\p{L}+/gu)) {
      const rango = new Range();
      rango.setStart(paseo.currentNode, palabra.index);
      rango.setEnd(paseo.currentNode, palabra.index + palabra[0].length);
      const renglones = new Set([...rango.getClientRects()].map(r => Math.round(r.top)));
      if (renglones.size > 1 && palabra[0].length < 14) partidas.push(palabra[0]);  // las más largas llevan guion
    }
  }
  return partidas;
}"""


@pytest.mark.parametrize('porcentaje', [100, 200])
@pytest.mark.parametrize('ancho', [360, 500, 768])  # celular, y ventanas de computador con su barra de scroll
def test_no_parte_palabras(abrir, ancho, porcentaje):
    p = abrir(ancho=ancho, script=f"localStorage.setItem('letra', {porcentaje})")
    for ruta in RUTAS:
        p.goto(ruta)
        assert p.evaluate(PALABRAS_PARTIDAS) == [], ruta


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


def test_atras_respeta_lo_elegido_en_otra_pagina(abrir):
    p = abrir(script="addEventListener('pageshow', e => { window.deMemoria = e.persisted })")
    p.get_by_role('link', name='Servicios').click()
    p.wait_for_url('**/servicios')
    p.get_by_role('button', name='Aumentar letra').click()
    p.get_by_role('button', name='Contraste').click()
    p.get_by_label('Velocidad').select_option('Rápida')
    p.evaluate('history.back()')
    p.wait_for_function("location.pathname === '/' && window.deMemoria")  # el navegador la devuelve como quedó
    expect(p.get_by_role('status').filter(has_text='125 %')).to_be_visible()
    assert letra(p) == 25
    expect(p.get_by_role('button', name='Contraste')).to_have_attribute('aria-pressed', 'true')
    expect(p.locator('body')).to_have_css('background-color', OSCURO)
    expect(p.get_by_label('Velocidad')).to_have_value('1.5')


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


# --- Lectura en voz alta ---

# Voz simulada: anota lo que le piden y termina cada frase cuando la prueba lo ordena.
# Copia dos manías de Chrome: la lista de voces puede llegar vacía, y cancel() avisa después con 'interrupted'.
VOZ = """(() => {
  let actual = null;
  window.dicho = [];
  window.SpeechSynthesisUtterance = class { constructor(text) { this.text = text; } };
  window.terminarFrase = (evento = 'end', datos = {}) => {
    const esta = actual;
    actual = null;
    esta?.['on' + evento]?.(datos);
    return Boolean(esta);
  };
  Object.defineProperty(window, 'speechSynthesis', {value: {
    getVoices: () => IDIOMAS.map(lang => ({lang})),
    speak(u) {
      actual = u;
      dicho.push({texto: u.text, idioma: u.voice?.lang ?? u.lang, velocidad: u.rate});
    },
    cancel() {
      const esta = actual;
      actual = null;
      sessionStorage.callado = 'sí';
      setTimeout(() => esta?.onerror?.({error: 'interrupted'}));
    },
  }});
})()"""


def voz(*idiomas):
    return VOZ.replace('IDIOMAS', json.dumps(idiomas))


def dicho(pagina):
    return pagina.evaluate('dicho')


@pytest.mark.parametrize('ruta', RUTAS)
def test_solo_suena_al_pedirlo_y_lee_todo_en_orden(abrir, ruta):
    p = abrir(ruta, script=voz('en-US', 'es-ES', 'es-MX'))
    esperado = p.evaluate("""() => {
      const copia = document.querySelector('main').cloneNode(true);
      copia.querySelectorAll('.audio, .oculto').forEach(e => e.remove());
      copia.querySelectorAll('img').forEach(i => i.replaceWith(i.alt));
      return copia.textContent.trim().split(/\\s+/).join(' ');
    }""")
    assert dicho(p) == []  # nunca arranca solo: hablaría encima del lector de pantalla

    escuchar = p.get_by_role('button', name='Escuchar esta página')
    escuchar.press('Enter')
    while p.evaluate('terminarFrase()'):
        pass
    frases = dicho(p)
    assert ' '.join(f['texto'] for f in frases) == esperado
    assert {f['idioma'] for f in frases} == {'es-MX'}  # acento latino antes que el de España
    assert max(len(f['texto']) for f in frases) <= 160  # Chrome corta a los 15 segundos las voces en línea
    expect(escuchar).to_be_visible()  # al terminar vuelve al principio


def test_pausa_y_continua_en_la_misma_frase(abrir):
    p = abrir(script=voz('es-MX', 'es_CO'))  # Android lo escribe con guion bajo
    p.get_by_role('button', name='Escuchar esta página').click()
    p.evaluate('terminarFrase()')
    frase = dicho(p)[1]
    assert frase['idioma'] == 'es_CO'

    p.keyboard.press('Escape')
    p.wait_for_timeout(50)  # llega el 'interrupted' de cancel(), que no debe avanzar ni avisar
    assert len(dicho(p)) == 2
    expect(p.locator('#audio-aviso')).to_be_empty()
    p.get_by_role('button', name='Continuar lectura').click()
    assert dicho(p)[2:] == [frase]
    p.get_by_role('button', name='Pausar lectura').click()
    expect(p.get_by_role('button', name='Continuar lectura')).to_be_visible()


def test_velocidad_repite_la_frase_y_se_recuerda(abrir):
    p = abrir(script=voz('es-MX'))
    p.get_by_role('button', name='Escuchar esta página').click()
    p.get_by_label('Velocidad').select_option('Rápida')
    assert [(f['texto'], f['velocidad']) for f in dicho(p)] == [('COOTRASIN', 1), ('COOTRASIN', 1.5)]
    p.get_by_role('link', name='Servicios').click()
    p.wait_for_url('**/servicios')
    expect(p.get_by_label('Velocidad')).to_have_value('1.5')


def test_resalta_la_frase_y_la_sigue_sin_quitarle_la_pagina(abrir):
    p = abrir('/servicios', script=voz('es-MX'), reduced_motion='reduce')
    p.get_by_role('button', name='Escuchar esta página').click()
    for _ in range(12):
        p.evaluate('terminarFrase()')
    resaltada = p.evaluate("""() => {
      const [rango] = CSS.highlights.get('leyendo');
      const frase = rango.getBoundingClientRect(), franja = document.querySelector('.audio').getBoundingClientRect();
      return {texto: rango.toString(), seVe: frase.top >= franja.bottom && frase.bottom <= innerHeight};
    }""")
    assert resaltada == {'texto': dicho(p)[-1]['texto'], 'seVe': True}

    p.evaluate('scrollTo(0, 0)')  # la persona se va a mirar otra parte
    p.evaluate('terminarFrase()')
    assert p.evaluate('scrollY') == 0


# Celular, portátil con Windows al 125 % y portátil con el zoom al 200 %.
@pytest.mark.parametrize('ancho, alto', [(390, 844), (1093, 490), (683, 319)])
@pytest.mark.parametrize('porcentaje', [100, 200])
def test_pausar_siempre_a_mano_sin_tapar_la_pagina(abrir, ancho, alto, porcentaje):
    p = abrir('/servicios', ancho, alto, script=f"localStorage.setItem('letra', {porcentaje})")
    p.get_by_text('Danza y rumba').scroll_into_view_if_needed()
    escuchar, lugar = p.get_by_role('button', name='Escuchar esta página'), p.evaluate('scrollY')
    expect(escuchar).to_be_in_viewport(ratio=1)
    assert p.locator('.audio').bounding_box()['height'] <= alto / 3
    escuchar.focus()
    assert p.evaluate('scrollY') == lugar > 0  # llegar con el teclado no hace perder el punto de lectura


def test_primer_clic_antes_de_cargar_las_voces(abrir):
    p = abrir(script=voz())
    p.get_by_role('button', name='Escuchar esta página').click()
    assert dicho(p) == [{'texto': 'COOTRASIN', 'idioma': 'es', 'velocidad': 1}]


def test_sin_voz_en_espanol_avisa(abrir):
    p = abrir(script=voz('en-US'))
    p.get_by_role('button', name='Escuchar esta página').click()
    expect(p.get_by_role('status').filter(has_text='voz en español')).to_be_visible()
    assert dicho(p) == []

    # El aviso agranda la franja: el enlace que queda debajo tiene que salir al recibir el foco.
    p.get_by_role('link', name='+57 301 6692885').evaluate('e => e.focus({preventScroll: true})')
    conoce = p.get_by_role('link', name='Conoce más')
    conoce.evaluate('e => scrollBy(0, e.getBoundingClientRect().top - 100)')
    p.keyboard.press('Shift+Tab')
    expect(conoce).to_be_focused()
    assert p.evaluate(FOCO)['seVe']


def test_error_de_audio_avisa_y_deja_reintentar(abrir):
    p = abrir(script=voz('es-MX'))
    p.get_by_role('button', name='Escuchar esta página').click()
    p.evaluate("terminarFrase('error', {error: 'synthesis-failed'})")
    aviso = p.get_by_role('status').filter(has_text='error')
    expect(aviso).to_be_visible()
    p.get_by_role('button', name='Continuar lectura').click()
    expect(aviso).to_have_count(0)
    assert [f['texto'] for f in dicho(p)] == ['COOTRASIN', 'COOTRASIN']


def test_salir_de_la_pagina_la_calla(abrir):
    p = abrir(script=voz('es-MX'))
    p.get_by_role('button', name='Escuchar esta página').click()
    # Con Atrás, el navegador puede devolver la página tal como quedó al salir.
    p.evaluate("dispatchEvent(new PageTransitionEvent('pagehide', {persisted: true}))")
    p.get_by_role('button', name='Continuar lectura').click()
    p.evaluate('sessionStorage.clear()')
    p.get_by_role('link', name='Servicios').click()
    p.wait_for_url('**/servicios')
    assert p.evaluate('sessionStorage.callado') == 'sí'


def test_sin_api_de_voz_no_hay_boton(abrir):
    p = abrir(script="Object.defineProperty(window, 'speechSynthesis', {value: undefined})")
    expect(p.get_by_role('button', name='Contraste')).to_be_visible()
    expect(p.get_by_role('button', name='Escuchar esta página')).to_have_count(0)
