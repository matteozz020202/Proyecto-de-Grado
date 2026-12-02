# Porcentaje de abono por establecimiento

Se reutiliza `Venue.deposit_percentage`, con valor predeterminado de **30%** y rango válido de **1 a 100**, con hasta dos decimales. Se configura en la edición administrativa del establecimiento y en los formularios de creación/edición del Django Admin existente.

El apartado «Configuración de reservas y pagos» incluye la descripción del anticipo y del saldo pagadero directamente en el establecimiento. Los permisos de administración permanecen iguales.

La migración `courts/0003_venue_deposit_percentage_bounds` actualiza el validador y los metadatos del campo existente. No añade columnas ni recalcula reservas o pagos. Debe ejecutarse con `python manage.py migrate` en cada entorno de despliegue.

El formulario valida el porcentaje y el servicio de cálculo también verifica el campo, incluso si un valor inválido se introdujo mediante ORM sin `full_clean()`. Un POST antiguo que omita el campo conserva el valor actual; en creación utiliza el predeterminado. Un campo explícitamente vacío o inválido se rechaza.

El servicio existente calcula primero el precio con promociones y después el abono. El resumen muestra total, porcentaje, abono y saldo restante. Las reservas y los intentos de pago conservan sus importes almacenados; cambiar el porcentaje solo afecta a nuevas reservas. Wompi sigue usando el importe almacenado del pago, convertido a centavos, con su firma de integridad habitual.

Pruebas específicas: `python manage.py test courts.test_deposit_settings --settings=config.test_settings`. Cubren creación, edición, límites, permisos, promociones, conservación histórica y correspondencia del importe y firma del checkout de Wompi, sin llamadas externas.
