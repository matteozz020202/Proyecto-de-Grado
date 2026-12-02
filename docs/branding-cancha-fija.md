# Identidad visual — Cancha Fija

Esta nota documenta exclusivamente la actualización de marca. La misma rama incluye posteriormente la configuración del porcentaje de abono, que sí incorpora una migración; véase `docs/venue-deposit-settings.md` antes de desplegar el conjunto.

Rama: `style/cancha-fija-branding`, creada desde `origin/main` después de la integración del PR #29. Esta tarea cambia presentación y recursos gráficos; no modifica modelos, migraciones, precios, reservas, Wompi, permisos, contratos de IA ni reglas de promociones/publicaciones.

## Recursos oficiales utilizados

No existía `branding_cancha_fija/` en el repositorio ni en Descargas. Se utilizaron los dos PNG adjuntos por el usuario:

| Adjunto | Ubicación definitiva |
| --- | --- |
| `Proyecto mi amor.png` | `users/static/users/branding/wordmark-source.png` |
| `Proyecto mi amor-11.png` | `users/static/users/branding/icon-source.png` |

Los originales se copian íntegros, con transparencia y sin modificar píxeles. Sus lienzos de 1366×768 contienen márgenes amplios. Para evitar recortes mediante offsets CSS y mantener legibilidad se usan vistas SVG que incorporan los mismos bytes PNG:

- `logo-horizontal.svg`: encuadre del nombre para navbars y splash.
- `logo-auth.svg`: nombre y tagline para login/registro.
- `icon.svg`: isotipo centrado en un lienzo cuadrado para splash, footer y favicon.

Estos archivos son envoltorios de presentación, no dibujos recreados ni modificaciones del logo. No contienen rutas del equipo ni dependen de archivos externos. El navegador debe poder servirlos como `image/svg+xml`.

Se retiran los dos PNG antiguos de `users/static/users/images/` porque ya no tienen referencias activas. El fondo, las imágenes deportivas y el fallback de canchas permanecen iguales.

## Componentes y CSS

`users/partials/brand_meta.html` centraliza favicon, nombre de aplicación y metadatos Open Graph de la nueva marca. Se incluye en las bases y documentos HTML públicos existentes. No se añade una imagen social inventada: los adjuntos no incluyen una pieza específica de Open Graph; puede incorporarse después si se suministra.

`users/static/users/css/branding.css` centraliza proporciones y ajuste de logos. Se eliminan las antiguas ventanas CSS con desplazamientos de los PNG en `home.css` y `auth.css`. Se conservan anchuras responsive, colores, tipografía, márgenes y estructura de las pantallas. Los enlaces a las hojas modificadas incluyen una nueva versión para evitar reutilizar CSS de recorte antiguo desde caché.

La interfaz técnica de Django Admin también muestra el nuevo nombre, logo y favicon. Se usa `templates/admin/base_site.html` y se habilita el directorio de templates del proyecto en `config/settings.py`, siguiendo la precedencia habitual de Django. `users/admin.py` solo cambia site_header/site_title/index_title; registros y permisos permanecen intactos. Se conserva el selector de tema del admin nativo.

## Textos actualizados

Home, splash, navbar, footer, autenticación, perfil, dashboard, reserva manual, resumen/base de reservas, retorno Wompi y asistente flotante usan Cancha Fija. Se revisaron títulos, descripción existente, textos accesibles, alt, nombre de aplicación y metadatos compartidos.

Las menciones de marca en los prompts pasan a Cancha Fija, incluido su nombre descriptivo. Se mantienen instrucciones, catálogo de métricas, schemas, validators, versión de contrato y llamadas a OpenAI. No se efectuaron solicitudes nuevas a OpenAI ni operaciones financieras externas por esta actualización.

README y la guía actual de Wompi también utilizan el nuevo nombre. No se renombra el repositorio ni su URL.

## Búsqueda final y compatibilidad

1. **Referencias visibles de la aplicación:** no quedan coincidencias del nombre anterior en templates, JavaScript o CSS de interfaz activos. Los logos antiguos se retiraron de los recursos fuente.
2. **Referencias técnicas conservadas:**
   - `Cancha_Lista_Core_v1_1_Ajustado.xlsx` en el importador y su test: nombre contractual de un archivo de datos existente; cambiarlo impediría reconocer el ZIP/Excel original.
   - `test@cancha-lista.test` en una fixture de importación: dato sintético de prueba, no un destinatario de correos ni texto de interfaz.
   - `https://cancha-lista.ngrok-free.app` en un test de retorno Wompi: caso de URL externa/configuración de túnel; no se alteran dominios, rutas ni variables de integración.
   - Prefijos transaccionales, variables de entorno, nombres de apps/tablas/modelos, migraciones y datos existentes permanecen sin cambios.
3. **Trazabilidad:** esta nota conserva las denominaciones anteriores únicamente al explicar compatibilidad. El historial Git también conserva los recursos y textos anteriores.

No se reescribe contenido de publicaciones, nombres de establecimientos o datos introducidos por usuarios en la base de datos. La actualización afecta la identidad de la plataforma, no contenido comercial almacenado.

## Verificación

```sh
.venv/bin/python manage.py test --settings=config.test_settings
.venv/bin/python manage.py makemigrations --check --dry-run --settings=config.test_settings
node --test tests/dashboard_insights.test.cjs
```

- Suite SQLite: 465 pruebas correctas, con 6 omisiones por requerir PostgreSQL.
- Suite PostgreSQL aislada: 465 pruebas correctas, sin omisiones.
- 4 pruebas JavaScript existentes correctas.
- Tres pruebas nuevas de presentación/assets: páginas públicas/autenticación/perfil, administración, fidelidad de los PNG incorporados y ausencia de rutas locales en SVG.
- Chrome en 1440, 768 y 375 px: 19 vistas, logos descargados/decodificados, proporciones, ausencia de nombre anterior en texto de interfaz y de desbordamiento horizontal, menús y landings ADMIN/USER. Se verifica que el favicon realmente dibuje píxeles del isotipo.
- Sin errores JavaScript. Sin pagos externos ni cambios en reservas. No hay migraciones nuevas ni modificaciones en Neon.

Las pruebas detectaron inicialmente una inclusión circular en el componente de metadatos durante el reemplazo. Se corrigió y se repitieron las suites completas. La precedencia de templates del admin técnico se resolvió mediante el directorio de templates del proyecto.

## Archivos

Nuevos: `users/static/users/branding/{wordmark-source.png,icon-source.png,logo-horizontal.svg,logo-auth.svg,icon.svg}`, `users/static/users/css/branding.css`, `users/templates/users/partials/brand_meta.html`, `templates/admin/base_site.html`, `users/test_branding.py` y este documento.

Modificados:

- `README.md`, `docs/wompi-sandbox-local.md`.
- `config/settings.py` (solo directorio de templates) y `users/admin.py` (solo nombre visible del sitio técnico).
- `users/static/users/css/home.css`, `auth.css`.
- `users/templates/users/home.html`, `auth_base.html`, `admin_base.html`, `account_form.html`, `partials/branded_navbar.html`, `partials/navbar.html`.
- `courts/templates/courts/establecimientos.html`, `canchas.html`, `disponibilidad.html`.
- `reservations/templates/reservations/booking_base.html`, `admin_dashboard.html`, `admin_crear_reserva.html`, `wompi_payment_return.html`.
- `chatbot/templates/chatbot/widget.html`, `chatbot/prompts.py`.
- `reservations/ai/prompts.py`, `reservations/test_ai.py` (nombre descriptivo del prompt).

Retirados: `users/static/users/images/logo-horizontal.png`, `logo-icon.png`.

## Despliegue

No requiere migrar la base ni cambiar variables de entorno. Publicar/recopilar los nuevos estáticos con el proceso habitual de despliegue (`collectstatic`) y comprobar que se incluyan SVG, PNG y la hoja compartida. La ruta nueva del favicon evita depender de la caché de los logos anteriores.

La vista previa local utiliza una base temporal separada de Neon. Una pieza social dedicada y la comprobación manual en otros navegadores pueden hacerse posteriormente, sin alterar la identidad ni la lógica del sistema.
