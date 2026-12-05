/*
 * Visor tipo revista del catálogo público.
 *
 * PDF.js (el que trae Odoo) dibuja cada página del PDF guardado en un canvas,
 * que se pasa a JPEG (blob:) dentro de un <img>; page-flip hojea esas páginas.
 * Se usa <img> y no el canvas porque page-flip clona la página mientras la
 * voltea y un canvas clonado sale en blanco. Solo se dibujan las páginas
 * cercanas a la actual y se liberan las lejanas, para no agotar la memoria
 * del celular con catálogos largos.
 */
import * as pdfjsLib from "/web/static/lib/pdfjs/build/pdf.js";

pdfjsLib.GlobalWorkerOptions.workerSrc = "/web/static/lib/pdfjs/build/pdf.worker.js";

const ANCHO_MAX_RENDER = 1800;
const PAGINAS_EN_MEMORIA = 16;
const COLOR_HEX = /^#[0-9a-fA-F]{3}([0-9a-fA-F]{3})?$/;

const app = document.getElementById("cf-app");
const libroEl = document.getElementById("cf-libro");
const estadoEl = document.getElementById("cf-estado");
const controlesEl = document.getElementById("cf-controles");
const paginaEl = document.getElementById("cf-pagina");
const anteriorEl = document.getElementById("cf-anterior");
const siguienteEl = document.getElementById("cf-siguiente");
const indiceEl = document.getElementById("cf-indice");
const pantallaEl = document.getElementById("cf-pantalla");

function aplicarColores() {
    for (const [dato, variable] of [["banda", "--cf-banda"], ["acento", "--cf-acento"]]) {
        const color = app.dataset[dato];
        if (color && COLOR_HEX.test(color)) {
            document.documentElement.style.setProperty(variable, color);
        }
    }
}

function mostrarEstado(texto) {
    estadoEl.textContent = texto;
    estadoEl.hidden = false;
}

function leerIndice() {
    try {
        const indice = JSON.parse(app.dataset.indice || "[]");
        return Array.isArray(indice) ? indice : [];
    } catch {
        return [];
    }
}

function llenarIndice(indice, totalPaginas) {
    const opciones = [{ titulo: "Portada", pagina: 1 }, ...indice];
    for (const { titulo, pagina } of opciones) {
        const numero = Number(pagina);
        if (!Number.isInteger(numero) || numero < 1 || numero > totalPaginas) {
            continue;
        }
        const opcion = document.createElement("option");
        opcion.value = String(numero - 1);
        opcion.textContent = `${titulo} · pág. ${numero}`;
        indiceEl.appendChild(opcion);
    }
    indiceEl.parentElement.hidden = indiceEl.options.length <= 2;
}

async function iniciar() {
    aplicarColores();
    const urlPdf = app.dataset.pdf;
    if (!urlPdf) {
        return;
    }

    let pdf;
    try {
        pdf = await pdfjsLib.getDocument({
            url: urlPdf,
            isEvalSupported: false,
            enableXfa: false,
            // Pide solo los rangos que hacen falta: abre rápido con datos móviles
            disableAutoFetch: true,
            disableStream: true,
        }).promise;
    } catch (error) {
        console.error(error);
        mostrarEstado("No se pudo abrir el catálogo. Puedes descargarlo en PDF con el botón de arriba.");
        return;
    }

    const total = pdf.numPages;
    const primera = await pdf.getPage(1);
    const tamano = primera.getViewport({ scale: 1 });

    const hojas = [];
    for (let i = 0; i < total; i++) {
        const hoja = document.createElement("div");
        hoja.className = "cf-hoja";
        hoja.dataset.i = String(i);
        if (i === 0 || i === total - 1) {
            hoja.dataset.density = "hard";
        }
        const img = document.createElement("img");
        img.alt = `Página ${i + 1} de ${total}`;
        img.draggable = false;
        hoja.appendChild(img);
        libroEl.appendChild(hoja);
        hojas.push(hoja);
    }

    const sinMovimiento = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const libro = new St.PageFlip(libroEl, {
        width: Math.round(tamano.width),
        height: Math.round(tamano.height),
        size: "stretch",
        minWidth: 260,
        maxWidth: 1000,
        minHeight: 368,
        maxHeight: 1414,
        showCover: true,
        usePortrait: true,
        autoSize: true,
        mobileScrollSupport: false,
        maxShadowOpacity: 0.35,
        flippingTime: sinMovimiento ? 1 : 700,
    });
    libro.loadFromHTML(hojas);

    const urls = new Map();
    const enCurso = new Map();

    function anchoObjetivo() {
        const hoja = hojas.find((h) => h.offsetWidth) || libroEl;
        const ancho = hoja.offsetWidth || libroEl.offsetWidth / 2;
        return Math.min(ANCHO_MAX_RENDER, Math.ceil(ancho * (window.devicePixelRatio || 1)));
    }

    function ponerImagen(i, url) {
        // Incluye las copias temporales que page-flip crea al voltear
        for (const img of libroEl.querySelectorAll(`.cf-hoja[data-i="${i}"] img`)) {
            if (url) {
                img.src = url;
            } else {
                img.removeAttribute("src");
            }
        }
    }

    async function dibujar(i) {
        if (i < 0 || i >= total || urls.has(i)) {
            return;
        }
        if (enCurso.has(i)) {
            return enCurso.get(i);
        }
        const tarea = (async () => {
            const pagina = await pdf.getPage(i + 1);
            const escala = anchoObjetivo() / pagina.getViewport({ scale: 1 }).width;
            const viewport = pagina.getViewport({ scale: escala });
            const canvas = document.createElement("canvas");
            canvas.width = Math.floor(viewport.width);
            canvas.height = Math.floor(viewport.height);
            const contexto = canvas.getContext("2d", { alpha: false });
            await pagina.render({ canvasContext: contexto, viewport }).promise;
            const blob = await new Promise((listo) => canvas.toBlob(listo, "image/jpeg", 0.9));
            canvas.width = canvas.height = 0;
            pagina.cleanup();
            const url = URL.createObjectURL(blob);
            urls.set(i, url);
            ponerImagen(i, url);
        })();
        enCurso.set(i, tarea);
        try {
            await tarea;
        } catch (error) {
            console.warn(`No se pudo dibujar la página ${i + 1}`, error);
        } finally {
            enCurso.delete(i);
        }
    }

    function liberar(actual) {
        if (urls.size <= PAGINAS_EN_MEMORIA) {
            return;
        }
        for (const [i, url] of urls) {
            if (Math.abs(i - actual) > PAGINAS_EN_MEMORIA / 2) {
                URL.revokeObjectURL(url);
                urls.delete(i);
                ponerImagen(i, null);
            }
        }
    }

    let ultimaPedida = 0;
    async function dibujarAlrededor(actual) {
        ultimaPedida = actual;
        for (const i of [actual, actual + 1, actual - 1, actual + 2, actual + 3, actual - 2, actual + 4, actual + 5]) {
            if (ultimaPedida !== actual) {
                return; // el lector ya pasó a otra página
            }
            await dibujar(i);
        }
        liberar(actual);
    }

    function actualizar(actual) {
        const enPar = libro.getOrientation() === "landscape" && actual > 0 && actual < total - 1;
        const derecha = enPar ? Math.min(actual + (actual % 2 ? 1 : 0), total - 1) : actual;
        const izquierda = enPar ? derecha - 1 : actual;
        paginaEl.textContent = izquierda !== derecha
            ? `Págs. ${izquierda + 1}–${derecha + 1} de ${total}`
            : `Pág. ${actual + 1} de ${total}`;
        anteriorEl.disabled = actual <= 0;
        siguienteEl.disabled = actual >= total - 1;
        dibujarAlrededor(actual);
    }

    libro.on("flip", (evento) => actualizar(evento.data));
    libro.on("changeOrientation", () => actualizar(libro.getCurrentPageIndex()));
    anteriorEl.addEventListener("click", () => libro.flipPrev());
    siguienteEl.addEventListener("click", () => libro.flipNext());
    document.addEventListener("keydown", (evento) => {
        if (evento.target instanceof HTMLSelectElement) {
            return;
        }
        if (evento.key === "ArrowRight") {
            libro.flipNext();
        } else if (evento.key === "ArrowLeft") {
            libro.flipPrev();
        }
    });

    llenarIndice(leerIndice(), total);
    indiceEl.addEventListener("change", () => {
        if (indiceEl.value === "") {
            return;
        }
        const destino = Number(indiceEl.value);
        indiceEl.value = "";
        libro.turnToPage(destino);
        actualizar(destino);
    });

    if (document.fullscreenEnabled) {
        pantallaEl.hidden = false;
        pantallaEl.addEventListener("click", () => {
            if (document.fullscreenElement) {
                document.exitFullscreen();
            } else {
                app.requestFullscreen().catch(() => {});
            }
        });
    }

    window.addEventListener("pagehide", () => {
        for (const url of urls.values()) {
            URL.revokeObjectURL(url);
        }
        pdf.destroy();
    });

    estadoEl.hidden = true;
    controlesEl.hidden = false;
    await dibujar(0);
    actualizar(0);
}

iniciar();
