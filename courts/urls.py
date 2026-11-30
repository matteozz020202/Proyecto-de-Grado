from django.urls import path
from . import views

app_name="courts"

urlpatterns=[
    path("",views.establecimientos,name="establecimientos"),
    path("<int:venue_id>/canchas/",views.canchas_establecimiento,name="canchas_establecimiento"),
    path("cancha/<int:cancha_id>/disponibilidad/",views.disponibilidad_cancha,name="disponibilidad_cancha"),

    path("admin/canchas/",views.admin_canchas,name="admin_canchas"),
    path("admin/establecimiento/<int:venue_id>/editar/",views.admin_editar_establecimiento,name="admin_editar_establecimiento"),
    path("admin/establecimiento/<int:venue_id>/cancha/nueva/",views.admin_crear_cancha,name="admin_crear_cancha"),
    path("admin/cancha/<int:cancha_id>/editar/",views.admin_editar_cancha,name="admin_editar_cancha"),
    path("admin/cancha/<int:cancha_id>/estado/",views.admin_cambiar_estado_cancha,name="admin_cambiar_estado_cancha"),
    path("admin/cancha/<int:cancha_id>/horarios/",views.admin_horarios_cancha,name="admin_horarios_cancha"),
    path("admin/cancha/<int:cancha_id>/horarios/nuevo/",views.admin_crear_horario,name="admin_crear_horario"),
    path("admin/horario/<int:horario_id>/editar/",views.admin_editar_horario,name="admin_editar_horario"),
    path("admin/horario/<int:horario_id>/eliminar/",views.admin_eliminar_horario,name="admin_eliminar_horario"),
]
