# Promociones, publicaciones y cancelación por horario

Rama: `feature/promotions-posts-cancellation`, basada en la versión integrada de `main` (`3c4e74b`). El trabajo de atributos de canchas/establecimientos permanece independiente en su rama de respaldo.

## Arquitectura reutilizada

- `reservations.services.cancel_reservation()`: único servicio de cancelación utilizado por usuario y administrador.
- `get_reservation_datetime()`: combinación de fecha/hora con la zona activa de Django (America/Bogota).
- `calculate_reservation_values()`: fuente de verdad del precio, duración, abono y saldo. Se reutiliza en disponibilidad, resumen, reservas públicas/manuales y las opciones del chatbot.
- `create_pending_reservation()`: validación de disponibilidad, conflictos, anticipación y bloqueo existente de Court/Venue. Guarda la instantánea del descuento.
- `create_wompi_payment_attempt()` y el checkout existente: consumen el abono guardado, sin recalcular promociones.
- `venues_for_user()` / `courts_for_user()`, `admin_required`, `admin_base.html`, `branded_navbar.html`, cards de catálogo, `ImageAdminForm` y fallback visual existentes.

No se duplican cálculo de precios, reservas, pagos ni disponibilidad. `marketing.pricing.applicable_promotion()` solo selecciona una promoción; la aritmética monetaria continúa en el servicio de reservas.

## Cancelación

`Reservation.can_cancel` exige estado CONFIRMED y un inicio estrictamente posterior a `timezone.now()`. Usa un datetime aware construido por el helper existente.

El servicio vuelve a cargar y bloquear la reserva antes de comprobar la regla. Si comenzó exactamente ahora, está en curso o ya terminó, lanza un error comprensible sin guardar cambios de estado, cancelación ni hold. Repetir un POST o modificar HTML no elude la regla.

Mis reservas y detalle administrativo ocultan Cancelar cuando no procede. La reserva permanece en el historial. El detalle administrativo muestra ahora los mensajes de error del backend; antes no tenía un bloque que los renderizara. Marcar como completada conserva su comportamiento anterior. No se añaden reglas de reembolso automático.

## Modelos nuevos

### `marketing.Promotion`

Establecimiento obligatorio, cancha opcional, nombre, descripción, fechas inicial/final, horas inicial/final, días ISO (lunes=1…domingo=7), porcentaje Decimal, actividad y timestamps.

- Solo porcentajes mayores que cero y menores que 100, con dos decimales.
- Fechas incluidas; la franja debe contener el horario completo de la reserva. No hay prorrateo.
- Cancha específica prevalece sobre promoción general, aunque su porcentaje sea menor. Nunca se acumulan.
- No se permiten promociones activas superpuestas del mismo alcance. Se comprueba la intersección real de fechas, días y horas; franjas adyacentes son válidas.
- Validación tanto en formulario como al guardar el modelo. Un bloqueo del establecimiento serializa creación, edición y activación concurrentes; la reserva ya bloqueaba Court/Venue. Se prueba en PostgreSQL que solo una de dos promociones concurrentes incompatibles puede guardarse.
- No se ofrecen franjas que crucen medianoche, consistente con los horarios del sistema.

### `marketing.Post`

Establecimiento obligatorio, título, descripción, imagen opcional, tipo PROMOTION/EVENT/GENERAL, promoción opcional, publicación/expiración aware, actividad y timestamps.

Un vínculo solo puede apuntar a una promoción del mismo establecimiento y solo para tipo PROMOTION. Se revalida al guardar. Los posts de promociones sin vínculo y los eventos son exclusivamente informativos.

La consulta pública exige actividad, establecimiento activo, publicación alcanzada y expiración no alcanzada (o vacía). No requiere un proceso programado que actualice filas. Un post no activa, desactiva ni modifica una promoción: cada módulo es independiente.

## Precio e historial

El cálculo devuelve `base_price`, `promotion`, `discount_percentage`, `discount_amount` y `final_price`, además del contrato existente (`duration_hours`, `total_amount`, `deposit_percentage`, `deposit_required`, `remaining_amount`). `total_amount` es el precio final compatible con los consumidores anteriores.

Se descuenta mediante Decimal y se redondea a dos decimales usando el criterio ya existente. El abono se calcula después del descuento. Todos los importes se vuelven a calcular en backend al crear la reserva; no se aceptan importes o porcentajes enviados por el cliente.

La reserva añade `base_amount`, `promotion`, `promotion_name`, `discount_percentage` y `discount_amount`. `total_amount` sigue guardando el valor final. El nombre y los importes son una instantánea: editar, desactivar o eliminar la promoción no cambia reservas ni pagos anteriores. La FK admite SET_NULL sin perder la instantánea. La instantánea nueva es de solo lectura en Django Admin, sin un selector que permita reasignar promociones manualmente. Los registros anteriores conservan sus importes: base desconocida=NULL y descuento=0, sin atribuirles promociones retrospectivas.

El flujo Wompi mantiene referencia, firma, hold, reintentos, webhook, consulta y conciliación existentes. Se prueba el importe en centavos y la firma del abono descontado, más el rechazo implícito de importes manipulados mediante el cálculo de servidor. No se envían pagos externos durante las pruebas.

## Interfaces

- Disponibilidad: los slots aplicables muestran PROMO, porcentaje, precio original tachado y precio final.
- Resumen: muestra original, descuento, final, abono y saldo cuando hay promoción; conserva el flujo anterior cuando no la hay.
- Historial y detalle administrativo: muestran los datos de descuento guardados.
- Navbar administrativo: añade Promociones y Publicaciones, con activo correcto y menú compacto antes de que las seis secciones desborden tablet.
- Formularios y listados usan el layout/CSS del Dashboard, paginación y formularios POST con CSRF.
- Las opciones de cancha/promoción se recargan al cambiar establecimiento sin reemplazar formularios, perder los otros campos ni copiar tokens CSRF. Hay alternativa por GET para usuarios sin JavaScript.
- Página pública de novedades y detalle de post, accesibles sin login, con cards y fallback existentes.
- Detalle de establecimiento: sección no vacía con hasta seis posts publicados del establecimiento. La página global está paginada a doce.

Los CTA siempre tienen destinos existentes: detalle informativo, establecimiento o disponibilidad de la cancha vinculada. La vigencia real del descuento se vuelve a comprobar al elegir horario; publicar un post no garantiza un descuento fuera de las condiciones de la promoción.

## URLs y endpoints

| URL | Método | Uso |
| --- | --- | --- |
| `/novedades/` | GET | Feed público |
| `/novedades/<id>/` | GET | Detalle publicado |
| `/gestion/promociones/` | GET | Listado del administrador |
| `/gestion/promociones/nueva/` | GET/POST | Crear promoción |
| `/gestion/promociones/<id>/editar/` | GET/POST | Editar promoción |
| `/gestion/promociones/<id>/estado/` | POST | Activar/desactivar |
| `/gestion/publicaciones/` | GET | Listado del administrador |
| `/gestion/publicaciones/nueva/` | GET/POST | Crear post e imagen |
| `/gestion/publicaciones/<id>/editar/` | GET/POST | Editar post e imagen |
| `/gestion/publicaciones/<id>/estado/` | POST | Activar/desactivar |

Los recursos administrativos se limitan a establecimientos gestionados por el usuario. Campos de relación enviados manualmente se validan contra los querysets autorizados; el modelo también comprueba coherencia entre establecimiento, cancha y promoción. El superusuario conserva el alcance establecido por los helpers actuales. No se modifican asignaciones ni roles. No se usa csrf_exempt.

## Migraciones y activación

- `marketing/0001_initial`: modelos y restricciones de porcentaje, fechas, horas y expiración.
- `reservations/0007_reservation_base_amount_reservation_discount_amount_and_more`: instantánea opcional de precios/promoción.

Se verificó el plan contra la conexión configurada: estas son las dos migraciones pendientes. **No se han aplicado cambios en Neon.** Se probaron en SQLite y PostgreSQL temporales, incluida una migración desde el esquema previo con reserva y pago existentes, comprobando que importes, estado y referencia no cambian.

Antes de servir esta versión en el entorno elegido:

```sh
.venv/bin/python manage.py migrate --plan
.venv/bin/python manage.py migrate
```

No hay dependencias ni variables de entorno nuevas; se reutiliza la configuración actual de imágenes y Wompi. La suite aislada no lee claves para enviar cargos.

## Verificación

```sh
.venv/bin/python manage.py test --settings=config.test_settings
.venv/bin/python manage.py makemigrations --check --dry-run --settings=config.test_settings
node --check marketing/static/marketing/admin_form.js
node --test tests/dashboard_insights.test.cjs
```

Resultados finales:

- 26 pruebas nuevas en `marketing/tests.py`.
- Suite SQLite: 454 pruebas, correcta, con 6 omisiones por requerir PostgreSQL.
- Suite PostgreSQL aislada: 454 pruebas correctas, sin omisiones, incluidas concurrencia de promociones y regresiones Wompi.
- 4 pruebas JavaScript existentes correctas; sintaxis del script y `git diff --check` sin errores.
- Chrome en 1440, 768 y 375 px: alta de promoción y post, carga dinámica de opciones sin perder título/nombre, navbar, imágenes/fallback, feed y detalle público, sección del establecimiento, descuento en disponibilidad/resumen y rechazo de cancelación pasada. Sin errores JS ni scroll horizontal general.
- Carga, eliminación y límite de tamaño de imagen de posts probados con almacenamiento temporal.

Las expectativas de navegación y número de consultas se actualizan por las dos secciones y la consulta acotada de posts del establecimiento. Una prueba antigua de concurrencia de expiración ahora utiliza un pago identificado pendiente: un checkout sin ID puede expirar por diseño en la política vigente. No se modificó esa política ni la lógica financiera.

## Archivos

Nuevos: app `marketing` con `apps.py`, `models.py`, `forms.py`, `pricing.py`, `views.py`, `urls.py`, `tests.py`, migración inicial e inicializadores; `static/marketing/admin_form.js`, `marketing.css`; templates `admin_list.html`, `admin_form.html`, `news.html`, `post_detail.html`, `post_cards.html`, `pagination.html`; migración de reservas 0007; este documento.

Modificados: `config/settings.py`, `config/urls.py`; `courts/views.py`, `courts/tests.py`, templates `canchas.html` y `disponibilidad.html`; `reservations/models.py`, `reservations/services.py`, `reservations/admin.py`, templates `admin_detalle_reserva.html`, `mis_reservas.html`, `resumen_reserva.html`, tests `test_admin_period_layout.py` y `test_payment_expiration_concurrency.py`; `users/navigation.py`, `users/static/users/css/admin.css`, templates `home.html` y `partials/branded_navbar.html`.

## Alcance posterior

No se añaden cupones, acumulación, IA creando precios, pricing por demanda, inscripciones a eventos, notificaciones, pagos de eventos ni calendarios que crucen medianoche. Los listados de promociones se consultan en tiempo real; una optimización de consultas por lotes podría añadirse si crece el catálogo. Cualquier escritura futura de promociones debe conservar la validación y el bloqueo del establecimiento, evitando `QuerySet.update()`/`bulk_create()` para saltarse el servicio de guardado.

## Ajuste posterior: landing por rol y presentación editorial

La implementación comercial anterior permanece intacta. Este ajuste modifica únicamente navegación y presentación, más un filtro público por los tipos ya existentes.

### Redirección

`users/navigation.py::login_destination()` devuelve el Dashboard de inmediato para cualquier administrador reconocido por el helper existente (staff, superusuario o grupo Administrador). Un `next` público, personal o administrativo no cambia ese landing. El administrador conserva acceso manual a páginas públicas.

El USER conserva sus destinos existentes y su `next` seguro. El registro público sigue creando usuarios normales y no admite elevar el rol desde un POST. La prueba de alta ADMIN simula una asignación de rol por un mecanismo confiable; no se introduce un formulario público de alta administrativa.

### Componentes visuales

- `marketing/templates/marketing/post_cards.html`: ahora es el feed editorial vertical, centrado a un máximo de 760 px, con establecimiento/tipo/fecha, imagen protagonista, título, descripción, vigencia y CTA textual. No utiliza el markup de cards del catálogo.
- `marketing/templates/marketing/venue_updates.html`: lista compacta independiente para **Actualidad del establecimiento**, con thumbnail, tipo, título, excerpt, fecha y enlace. Permanece después de Canchas y solo aparece si hay publicaciones vigentes del establecimiento.
- `marketing/templates/marketing/post_image.html`: fragmento compartido de imagen que mantiene imagen subida/fallback y el mecanismo de recuperación existente. Se reutiliza únicamente el recurso de imagen, no la composición de cancha/card.
- `marketing/static/marketing/marketing.css`: estilos editoriales y responsive sobre la identidad existente, sin nuevas funciones sociales ni paleta diferente.
- `marketing/templates/marketing/news.html`: chips Todos, Promociones, Eventos y Novedades.
- `marketing/views.py::news()`: filtra el queryset publicado con `tipo=PROMOTION|EVENT|GENERAL`; tipos desconocidos equivalen a Todos. La paginación conserva el filtro en `marketing/templates/marketing/pagination.html`.
- `courts/templates/courts/canchas.html`: cambia el título e incluye la lista compacta. Las cards de canchas permanecen iguales.

Los títulos enlazan al detalle existente. La promoción conserva su enlace informativo; Evento/Novedad pueden utilizar el destino de establecimiento ya definido por `Post.destination_url`. No se modifica ese helper ni se añaden endpoints de CTA.

### Pruebas de este ajuste

Se añade `users/test_auth_role_landing.py` (7 pruebas), una prueba de filtros/paginación en `marketing/tests.py` y se actualiza la expectativa del título de Actualidad. Se conservan las pruebas de publicaciones vigentes y aislamiento por establecimiento.

Resultado: **462 pruebas correctas en PostgreSQL aislado**, **462 en SQLite con 6 omisiones esperadas**, y **4 pruebas JavaScript existentes correctas**. No hay migraciones nuevas en este ajuste.

Chrome verificado en 1440, 768 y 375 px: una columna central, imágenes de altura acotada, filtros, miniaturas, prioridad de Canchas, ausencia de desbordamiento horizontal, login ADMIN con next público → Dashboard, login/registro USER conservando next y acceso público sin exigir login. Sin errores JavaScript ni cambios en reservas/pagos.

Capturas de validación local: `/private/tmp/editorial-feed-1440.png`, `/private/tmp/editorial-feed-375.png`, `/private/tmp/editorial-venue-1440.png` y `/private/tmp/editorial-venue-375.png`.
