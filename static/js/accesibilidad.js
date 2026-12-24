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

    // --- Tamaño de letra y contraste ---

    const limitar = porcentaje => Math.min(200, Math.max(100, porcentaje));
    let letra = limitar(Number(leer('letra')) || 100);
    let tema = leer('tema'); // 'claro', 'oscuro' o nada: el del sistema
    const esOscuro = () => tema ? tema === 'oscuro' : oscuroDelSistema.matches;

    const aplicar = () => {
        raiz.style.setProperty('--letra', letra / 100);
        if (tema) raiz.style.colorScheme = esOscuro() ? 'dark' : 'light';
    };

    raiz.classList.add('js');
    aplicar();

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
        mostrar();
    };

    document.addEventListener('DOMContentLoaded', prepararAjustes);
})();
