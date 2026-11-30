from django.contrib import messages
from django.http import Http404
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST
from django.views.decorators.cache import never_cache
from courts.access import venues_for_user
from users.decorators import admin_required
from .forms import PromotionForm, PostForm
from .models import Promotion, Post


KINDS = {
    'promotion': (Promotion, PromotionForm, 'Promociones', 'marketing:admin_promotions'),
    'post': (Post, PostForm, 'Publicaciones', 'marketing:admin_posts'),
}


def owned(request, model):
    return model.objects.filter(venue__in=venues_for_user(request.user))


@never_cache
@admin_required
def resource_list(request, kind):
    model, _, title, _ = KINDS[kind]
    items = owned(request, model).select_related('venue', 'court' if kind == 'promotion' else 'promotion')
    return render(request, 'marketing/admin_list.html', {'kind':kind,'title':title,
        'page':Paginator(items,20).get_page(request.GET.get('page'))})


@never_cache
@admin_required
def resource_edit(request, kind, pk=None):
    model, form_class, title, target = KINDS[kind]
    instance = get_object_or_404(owned(request, model), pk=pk) if pk else None
    initial = {}
    # Cambiar establecimiento recarga opciones por GET, sin guardar ni exponer datos ajenos.
    if request.method == 'GET' and request.GET.get('venue'):
        try:
            venue_id = int(request.GET['venue'])
        except (ValueError, TypeError):
            raise Http404 from None
        initial['venue'] = get_object_or_404(venues_for_user(request.user), pk=venue_id).pk
    form = form_class(request.POST if request.method=='POST' else None, request.FILES or None,
        user=request.user, instance=instance, initial=initial)
    if request.method=='POST' and form.is_valid():
        try:
            form.save()
        except ValidationError as error:
            # Revalidación bajo bloqueo: captura un conflicto creado mientras se enviaba el formulario.
            form.add_error(None, error)
        else:
            messages.success(request, 'Los cambios fueron guardados correctamente.')
            return redirect(target)
    return render(request, 'marketing/admin_form.html', {'form':form,'kind':kind,'title':title,'instance':instance,'list_url':target})


@never_cache
@admin_required
@require_POST
def resource_state(request, kind, pk):
    model, _, _, target = KINDS[kind]
    item = get_object_or_404(owned(request, model), pk=pk)
    if request.POST.get('active') not in ('0','1'):
        messages.error(request,'La acción no es válida.')
        return redirect(target)
    try:
        with transaction.atomic():
            # Orden de bloqueos común con Promotion.save: Venue antes del recurso.
            list(venues_for_user(request.user).select_for_update().filter(pk=item.venue_id))
            item = get_object_or_404(owned(request, model).select_for_update(), pk=pk)
            item.is_active = request.POST['active']=='1'
            item.full_clean()
            item.save()
    except ValidationError as error:
        messages.error(request, error.messages[0])
    else:
        messages.success(request, 'Estado actualizado.')
    return redirect(target)


@never_cache
def news(request):
    posts = Post.objects.published().select_related('venue','promotion__court')
    selected_type = request.GET.get('tipo', '')
    if selected_type not in Post.Type.values:
        selected_type = ''
    if selected_type:
        posts = posts.filter(post_type=selected_type)
    return render(request,'marketing/news.html',{'page':Paginator(posts,12).get_page(request.GET.get('page')),
        'selected_type':selected_type,'post_types':Post.Type.choices})


@never_cache
def post_detail(request, pk):
    post = get_object_or_404(Post.objects.published().select_related('venue','promotion__court'),pk=pk)
    return render(request,'marketing/post_detail.html',{'post':post})
