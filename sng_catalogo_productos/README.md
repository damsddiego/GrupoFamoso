# SNG - Catálogo de productos (flipbook + PDF)

Catálogo de productos de una compañía que se comparte con un enlace público.
El enlace se hojea como revista y el catálogo se descarga en PDF. No lleva
precios: solo foto, código, nombre, marca y descripción de venta.

Menú: **Ventas › Productos › Catálogos**. Lo ven los vendedores, que pueden
copiar el enlace. Solo los gerentes de ventas crean catálogos, generan el PDF y
regeneran enlaces.

## Cómo funciona

1. Un catálogo pertenece a una compañía y define qué productos entran: categorías,
   marcas, etiquetas, solo con foto y solo con existencia. Entran los productos
   vendibles de tipo bien cuya compañía es exactamente la del catálogo.
2. El PDF lo genera el cron **Catálogos de productos: generar PDF**:
   - todas las noches a las 02:00 de Costa Rica (08:00 UTC) para los catálogos vigentes;
   - en cualquier momento con el botón **Generar PDF ahora**, que solo despierta al cron.
3. El PDF queda como adjunto privado del catálogo. La página pública
   `/catalogo/<id>/<token>` lo muestra con PDF.js (el de Odoo) y page-flip, y
   `/catalogo/<id>/<token>/pdf` lo entrega para descargar.

Fotos: se incrustan en el PDF como JPEG de 512 px con fondo blanco (`_imagen_jpeg`).
Odoo solo deja abrir BMP/GIF/JPEG/PNG en PIL (`Image.preinit()` en
`odoo/tools/image.py`) y muchas fotos de producto son WebP, así que el modelo
importa `PIL.WebPImagePlugin` (desde 18.0.1.0.1; antes salían «Sin foto»).

Visor (`static/src/js/flipbook.js`): PDF.js dibuja cada página en un canvas que se
pasa a JPEG dentro de un `<img>` (page-flip clona las páginas al voltearlas y un
canvas clonado sale en blanco); solo se dibujan las páginas cercanas a la actual.
En computadora se ven dos páginas y en celular una. Como en el celular una página
A4 entera queda chica y page-flip se queda con los gestos táctiles (no deja
pellizcar), hay un modo **Ampliar**: botón en la barra o doble toque/doble clic
sobre una página. Abre esa página en alta resolución (hasta 2.400 px) en una capa
aparte donde se acerca con − / + (100 % a 300 %), se pellizca y se desplaza, y se
puede pasar de página; al cerrar, el libro queda en la última página vista. Para
que el doble toque no hojee, page-flip va con `disableFlipByClick` (un toque solo
hojea en las esquinas; deslizar sigue hojeando). Los estáticos se piden con
`?v=<versión del módulo>` porque los celulares los guardan varios días.

Agrupación: por categoría (el **nivel** decide si la sección es la categoría raíz o
una subcategoría) o por marca (atributo con *Is Brand?* de Theme Prime). Cada
sección empieza en página nueva; las páginas llevan 6 productos (2 × 3). Si hay más
de una sección, después de la portada va un índice, que el visor usa para saltar a
cada sección.

## Seguridad del enlace

- Token de 256 bits (`secrets.token_urlsafe(32)`), comparado con `consteq`.
  El campo se llama `token_publico` y no `access_token` a propósito: así
  `/web/content` y el resto de Odoo no lo aceptan como llave del registro.
- ID inexistente, token incorrecto, catálogo archivado o vencido: el mismo 404.
- **Regenerar enlace** invalida el anterior al instante. Un PDF ya descargado no se
  puede retirar.
- La ruta pública solo entrega el adjunto guardado: no lee productos ni ejecuta
  wkhtmltopdf, así que un visitante no puede cargar el servidor.
- El adjunto es privado (`public=False`, sin `access_token`) y no se alcanza por
  `/web/content`.
- La página no carga nada de terceros. Cabeceras: CSP restrictiva (solo archivos
  propios; el hash autoriza el `<style>` que inyecta page-flip), `X-Robots-Tag:
  noindex`, `Referrer-Policy: no-referrer`, `X-Frame-Options: DENY`, `nosniff`.
- Rutas `GET`/`HEAD` con `save_session=False`: las visitas no crean sesiones.
- Los textos van escapados y no se usan campos HTML del producto.
- El token aparece en los logs de acceso de Odoo y Caddy, como cualquier URL.

Límites: `sng_catalogo.max_productos` (600 por defecto) y `sng_catalogo.max_mb`
(60 por defecto). Si un catálogo los pasa, el PDF no se genera y el error queda en
el catálogo y en su historial.

## Despliegue

### 1. Dirección pública

Parámetro del sistema `sng_catalogo.base_url`, por ejemplo
`https://catalogos.sngcloud.app`. Sin él, el formulario no muestra enlace: así no se
reparte por error un enlace con la dirección del ERP.

### 2. Caddy (`/etc/caddy/Caddyfile`)

Dirección dedicada que solo deja pasar el catálogo; todo lo demás responde 404:

```
http://catalogos.sngcloud.app {
    encode gzip
    header {
        X-Content-Type-Options "nosniff"
        Referrer-Policy "no-referrer"
        X-Robots-Tag "noindex, nofollow"
    }
    @catalogo path /catalogo/* /sng_catalogo_productos/static/* /web/static/lib/pdfjs/*
    handle @catalogo {
        reverse_proxy 127.0.0.1:8069
    }
    handle {
        respond 404
    }
}
```

Luego `sudo caddy validate --config /etc/caddy/Caddyfile` y `sudo systemctl reload caddy`.

### 3. Cloudflare Tunnel (`/etc/cloudflared/config.yml`)

Antes de la regla final `- service: http_status:404`:

```yaml
  - hostname: catalogos.sngcloud.app
    service: http://localhost:80
```

Crear el DNS con `cloudflared tunnel route dns <túnel> catalogos.sngcloud.app` y
reiniciar `cloudflared`. Conviene una regla de rate limiting para esa dirección en
Cloudflare.

### 4. Comprobación

En `https://catalogos.sngcloud.app` el enlace de un catálogo abre el visor, y
`/web/login`, `/shop`, `/xmlrpc/2/common` y `/web/database/manager` responden 404.

## Pruebas

```bash
./odoo18-venv/bin/python3 ./odoo18/odoo-bin -c ./odoo18-test.conf -d <base de prueba> \
  -i sng_catalogo_productos --test-enable --test-tags /sng_catalogo_productos \
  --workers=0 --http-port=8099 --stop-after-init
```

`test_catalogo.py` cubre productos por compañía, filtros, secciones, paginación,
límites, escape de texto, generación real del PDF (wkhtmltopdf), cron, token y
permisos. `test_enlace_publico.py` cubre las rutas públicas: cabeceras, el mismo
404 para todo enlace inválido, descarga y que el adjunto no salga por otras rutas.

## Librerías

- PDF.js 4.3.136: el que trae Odoo en `web/static/lib/pdfjs`.
- page-flip 2.0.7 (MIT) en `static/lib/page-flip/`, sin cambios. Si se actualiza, hay
  que recalcular el hash de su `<style>` en `controllers/main.py`
  (ver `static/lib/page-flip/VERSION.txt`).
