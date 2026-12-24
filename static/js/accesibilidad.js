// Va en <head> y sin defer: aplica lo guardado antes de pintar, para que la página no parpadee.
(() => {
    const raiz = document.documentElement;
    const oscuroDelSistema = matchMedia('(prefers-color-scheme: dark)');

    // Con el almacenamiento bloqueado todo funciona, solo que no se recuerda.
    const leer = clave => {
        try { return localStorage.getItem(clave); } catch { return null; }
    };
    const guardar = (clave, valor) => {
        try { localStorage.setItem(clave, valor); } catch { /* no se recuerda */ }
    };
    // Con Atrás, el navegador devuelve la página como quedó, sin lo que se eligió después en otra.
    const alVolver = tarea => addEventListener('pageshow', e => {
        if (e.persisted) tarea();
    });

    // --- Tamaño de letra y contraste ---

    const limitar = porcentaje => Math.min(200, Math.max(100, porcentaje));
    let letra = 100;
    let tema; // 'claro', 'oscuro' o nada: el del sistema
    const esOscuro = () => tema ? tema === 'oscuro' : oscuroDelSistema.matches;

    const aplicar = () => {
        raiz.style.setProperty('--letra', letra / 100);
        if (tema) raiz.style.colorScheme = esOscuro() ? 'dark' : 'light';
    };
    const recordar = () => {
        letra = limitar(Number(leer('letra')) || letra);
        tema = leer('tema') || tema;
        aplicar();
    };

    raiz.classList.add('js');
    recordar();

    const prepararAjustes = () => {
        const menos = document.getElementById('letra-menos');
        const mas = document.getElementById('letra-mas');
        const actual = document.getElementById('letra-actual');
        const contraste = document.getElementById('contraste');

        const mostrar = () => {
            actual.textContent = `${letra} %`;
            menos.setAttribute('aria-disabled', letra === 100);
            mas.setAttribute('aria-disabled', letra === 200);
            contraste.setAttribute('aria-pressed', esOscuro());
        };
        const cambiarLetra = paso => {
            letra = limitar(letra + paso);
            guardar('letra', letra);
            aplicar();
            mostrar();
        };

        menos.addEventListener('click', () => cambiarLetra(-25));
        mas.addEventListener('click', () => cambiarLetra(25));
        contraste.addEventListener('click', () => {
            tema = esOscuro() ? 'claro' : 'oscuro';
            guardar('tema', tema);
            aplicar();
            mostrar();
        });
        oscuroDelSistema.addEventListener('change', mostrar);
        alVolver(() => {
            recordar();
            mostrar();
        });
        mostrar();
    };

    // --- Lectura en voz alta ---

    const voz = window.speechSynthesis;
    if (voz) {
        raiz.classList.add('voz');
        voz.getVoices(); // Chrome carga la lista con la primera petición y la entrega más tarde
    }

    // Primero una voz colombiana, después cualquier otra latina y al final la de España.
    const elegirVoz = () => {
        const voces = voz.getVoices().filter(v => /^es([-_]|$)/i.test(v.lang));
        return voces.find(v => /CO$/i.test(v.lang)) || voces.find(v => !/ES$/i.test(v.lang)) || voces[0];
    };

    // Una frase por vez. Las largas se parten en una coma: Chrome corta a los 15 segundos las voces en línea.
    const FRASE = /[^.!?]{80,}?,\s+|.+?[.!?]+(?:\s+|$)|.+/gs;

    const buscarFrases = () => {
        const frases = [];
        const paseo = document.createTreeWalker(document.querySelector('main'), NodeFilter.SHOW_ELEMENT | NodeFilter.SHOW_TEXT);
        while (paseo.nextNode()) {
            const nodo = paseo.currentNode;
            const texto = nodo.alt || nodo.data; // de una imagen se lee su descripción
            if (!texto?.trim() || nodo.parentElement.closest('.audio, .oculto')) continue;
            for (const { 0: trozo, index } of texto.matchAll(FRASE)) {
                const rango = new Range();
                rango.selectNode(nodo);
                if (nodo.data) {
                    rango.setStart(nodo, index);
                    rango.setEnd(nodo, index + trozo.trimEnd().length);
                }
                frases.push({ texto: trozo.trim(), rango });
            }
        }
        return frases;
    };

    const prepararAudio = () => {
        const boton = document.getElementById('escuchar');
        const velocidad = document.getElementById('velocidad');
        const aviso = document.getElementById('audio-aviso');

        // Resalta sin tocar el HTML, para no estorbar al lector de pantalla.
        const resaltado = window.Highlight && new Highlight();
        if (resaltado) CSS.highlights.set('leyendo', resaltado);

        let frases;
        let indice = 0;
        let locucion = null; // la que suena ahora; lo que avisen las canceladas llega tarde y se ignora

        const callar = () => {
            locucion = null;
            voz.cancel();
        };
        // No usa voz.pause(), que falla en Android: calla y después repite la frase.
        const pausar = () => {
            if (!locucion) return;
            callar();
            boton.textContent = 'Continuar lectura';
        };

        const seVe = ({ rango }) => {
            const { top, bottom } = rango.getBoundingClientRect();
            return bottom > 0 && top < innerHeight;
        };
        const acercar = ({ rango }) => {
            const { top, bottom } = rango.getBoundingClientRect();
            const franja = boton.parentElement.getBoundingClientRect();
            if (top < franja.bottom || bottom > innerHeight) scrollBy(0, top - innerHeight / 3);
        };

        const decir = () => {
            const frase = frases[indice];
            const esta = locucion = new SpeechSynthesisUtterance(frase.texto);
            esta.voice = elegirVoz();
            esta.lang = esta.voice?.lang || raiz.lang;
            esta.rate = Number(velocidad.value);
            esta.onend = () => {
                if (locucion !== esta) return;
                // Si la persona se fue a mirar otra parte, no se la trae de vuelta.
                const acompanar = seVe(frase);
                indice += 1;
                if (indice === frases.length) return terminar();
                if (acompanar) acercar(frases[indice]);
                decir();
            };
            esta.onerror = () => {
                if (locucion !== esta) return;
                pausar();
                aviso.textContent = 'El audio se detuvo por un error. Pulse «Continuar lectura» para intentarlo otra vez.';
            };
            resaltado?.clear();
            resaltado?.add(frase.rango);
            voz.speak(esta);
        };

        const terminar = () => {
            locucion = null;
            indice = 0;
            resaltado?.clear();
            boton.textContent = 'Escuchar esta página';
        };

        boton.addEventListener('click', () => {
            if (locucion) return pausar();
            aviso.textContent = '';
            if (voz.getVoices().length && !elegirVoz()) {
                aviso.textContent = 'Este dispositivo no tiene una voz en español. Puede instalarla en los ajustes de voz del sistema.';
                return;
            }
            frases ??= buscarFrases();
            boton.textContent = 'Pausar lectura';
            acercar(frases[indice]);
            decir();
        });

        const recordarVelocidad = () => {
            velocidad.value = leer('velocidad') || velocidad.value;
            if (!velocidad.value) velocidad.value = '1'; // lo guardado ya no es una de las opciones
        };
        recordarVelocidad();
        alVolver(recordarVelocidad);
        velocidad.addEventListener('change', () => {
            guardar('velocidad', velocidad.value);
            if (!locucion) return;
            callar();
            decir();
        });

        addEventListener('keydown', e => {
            if (e.key === 'Escape') pausar();
        });
        addEventListener('pagehide', pausar);
    };

    document.addEventListener('DOMContentLoaded', () => {
        prepararAjustes();
        prepararAudio();
    });
})();
