from django.urls import path
from . import views

app_name = 'marketing'
urlpatterns = [
    path('novedades/',views.news,name='news'),
    path('novedades/<int:pk>/',views.post_detail,name='post_detail'),
    path('gestion/promociones/',views.resource_list,{'kind':'promotion'},name='admin_promotions'),
    path('gestion/promociones/nueva/',views.resource_edit,{'kind':'promotion'},name='promotion_create'),
    path('gestion/promociones/<int:pk>/editar/',views.resource_edit,{'kind':'promotion'},name='promotion_edit'),
    path('gestion/promociones/<int:pk>/estado/',views.resource_state,{'kind':'promotion'},name='promotion_state'),
    path('gestion/publicaciones/',views.resource_list,{'kind':'post'},name='admin_posts'),
    path('gestion/publicaciones/nueva/',views.resource_edit,{'kind':'post'},name='post_create'),
    path('gestion/publicaciones/<int:pk>/editar/',views.resource_edit,{'kind':'post'},name='post_edit'),
    path('gestion/publicaciones/<int:pk>/estado/',views.resource_state,{'kind':'post'},name='post_state'),
]
