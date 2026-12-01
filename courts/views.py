from datetime import date
from django.contrib import messages
from django.db import transaction
from django.db.models import Count,Min,Q
from django.shortcuts import get_object_or_404,redirect,render
from django.utils import timezone
from django.views.decorators.http import require_POST

from reservations.models import Reservation
from reservations.services import calculate_reservation_values,get_availability
from users.decorators import admin_required

from .access import courts_for_user,venues_for_user
from .forms import CourtForm,CourtScheduleForm,VenueForm
from .models import Court,CourtSchedule,Venue
from marketing.models import Post


PROTECTED_FUTURE_STATUSES = ["PENDING_PAYMENT", "CONFIRMED", "COMPLETED"]


def _protected_future_reservations(court):
    now = timezone.localtime()
    return Reservation.objects.filter(
        Q(reservation_date__gt=now.date())
        | Q(reservation_date=now.date(), end_time__gt=now.time()),
        court=court,
        reservation_status__in=PROTECTED_FUTURE_STATUSES,
    )


def _schedule_change_preserves_reservations(court, replaced=None, candidate=None):
    schedules = list(court.schedules.filter(is_active=True))
    if replaced is not None:
        schedules = [schedule for schedule in schedules if schedule.pk != replaced.pk]
    if candidate is not None and candidate.is_active:
        schedules.append(candidate)

    for reservation in _protected_future_reservations(court):
        if not any(
            schedule.day_of_week == reservation.reservation_date.isoweekday()
            and schedule.start_time <= reservation.start_time
            and schedule.end_time >= reservation.end_time
            for schedule in schedules
        ):
            return False
    return True


def establecimientos(request):
    venues=Venue.objects.filter(is_active=True).annotate(
        active_court_count=Count("courts",filter=Q(courts__is_active=True)),
        starting_price=Min("courts__price_per_hour",filter=Q(courts__is_active=True,courts__price_per_hour__gte=0)),
    ).order_by("venue_name","venue_id")
    return render(request,"courts/establecimientos.html",{"establecimientos":venues})


def canchas_establecimiento(request,venue_id):
    venue=get_object_or_404(Venue,venue_id=venue_id,is_active=True)
    courts=Court.objects.filter(venue=venue,is_active=True).order_by("court_name","court_id")
    return render(request,"courts/canchas.html",{"establecimiento":venue,"canchas":courts,"venue_posts":Post.objects.published().filter(venue=venue).select_related("venue","promotion__court")[:6]})


def disponibilidad_cancha(request,cancha_id):
    court=get_object_or_404(
        Court.objects.select_related("venue"),
        court_id=cancha_id,is_active=True,venue__is_active=True
    )
    selected_date=None
    slots=None
    error=None
    today=timezone.localdate()
    date_parameter=request.GET.get("fecha")

    if date_parameter:
        try:
            selected_date=date.fromisoformat(date_parameter)
            if selected_date<today:
                error="No puedes consultar disponibilidad para una fecha anterior a hoy."
            else:
                slots=get_availability(court,selected_date)
        except ValueError:
            error="La fecha seleccionada no es válida."

    if slots:
        for slot in slots:
            slot["values"]=calculate_reservation_values(
                court,selected_date,slot["start_time"],slot["end_time"]
            )
            slot["one_hour"]=slot["values"]["duration_hours"]==1

    return render(request,"courts/disponibilidad.html",{
        "cancha":court,"fecha_seleccionada":selected_date,
        "slots":slots,"error":error,"hoy":today
    })


@admin_required
def admin_canchas(request):
    venues=venues_for_user(request.user).prefetch_related("courts").order_by("venue_name","venue_id")
    return render(request,"courts/admin_canchas.html",{"venues":venues})


@admin_required
def admin_editar_establecimiento(request,venue_id):
    venue=get_object_or_404(venues_for_user(request.user),pk=venue_id)
    form=VenueForm(request.POST or None,request.FILES or None,instance=venue)

    if request.method=="POST" and form.is_valid():
        form.save()
        messages.success(request,"El establecimiento fue actualizado correctamente.")
        return redirect("courts:admin_canchas")

    return render(request,"courts/admin_editar_establecimiento.html",{
        "form":form,"venue":venue
    })


@admin_required
def admin_editar_cancha(request,cancha_id):
    court=get_object_or_404(courts_for_user(request.user),pk=cancha_id)
    form=CourtForm(request.POST or None,request.FILES or None,instance=court)

    if request.method=="POST" and form.is_valid():
        form.save()
        messages.success(request,"La cancha fue actualizada correctamente.")
        return redirect("courts:admin_canchas")

    return render(request,"courts/admin_editar_cancha.html",{
        "form":form,"court":court
    })


@admin_required
def admin_crear_cancha(request, venue_id):
    venue = get_object_or_404(venues_for_user(request.user), pk=venue_id)
    form = CourtForm(request.POST or None, request.FILES or None)
    if request.method == "POST":
        if form.is_valid():
            court = form.save(commit=False)
            court.venue = venue
            court.save()
            messages.success(request, "La cancha fue creada correctamente.")
            return redirect("courts:admin_canchas")
        messages.error(request, "Revisa los datos señalados antes de guardar la cancha.")
    return render(request, "courts/admin_form_cancha.html", {"form": form, "venue": venue})


@admin_required
@require_POST
@transaction.atomic
def admin_cambiar_estado_cancha(request, cancha_id):
    court = get_object_or_404(
        courts_for_user(request.user).select_for_update(), pk=cancha_id
    )
    if court.is_active and _protected_future_reservations(court).exists():
        messages.error(
            request,
            "No se puede desactivar la cancha porque tiene reservas futuras pendientes, confirmadas o protegidas.",
        )
        return redirect("courts:admin_canchas")
    court.is_active = not court.is_active
    court.save(update_fields=["is_active"])
    messages.success(
        request,
        f"La cancha fue {'activada' if court.is_active else 'desactivada'} correctamente.",
    )
    return redirect("courts:admin_canchas")


@admin_required
def admin_horarios_cancha(request, cancha_id):
    court = get_object_or_404(courts_for_user(request.user), pk=cancha_id)
    return render(request, "courts/admin_horarios.html", {
        "court": court,
        "schedules": court.schedules.all(),
    })


@admin_required
@transaction.atomic
def admin_crear_horario(request, cancha_id):
    court = get_object_or_404(
        courts_for_user(request.user).select_for_update(), pk=cancha_id
    )
    form = CourtScheduleForm(request.POST or None, court=court)
    if request.method == "POST":
        if form.is_valid():
            schedule = form.save(commit=False)
            schedule.court = court
            schedule.save()
            messages.success(request, "El horario fue agregado correctamente.")
            return redirect("courts:admin_horarios_cancha", cancha_id=court.pk)
        messages.error(request, "Revisa los datos del horario.")
    return render(request, "courts/admin_form_horario.html", {
        "form": form, "court": court, "editing": False,
    })


@admin_required
@transaction.atomic
def admin_editar_horario(request, horario_id):
    schedule = get_object_or_404(
        CourtSchedule.objects.select_for_update().select_related("court", "court__venue"),
        pk=horario_id,
        court__in=courts_for_user(request.user),
    )
    court = Court.objects.select_for_update().get(pk=schedule.court_id)
    schedule.court = court
    form = CourtScheduleForm(request.POST or None, instance=schedule, court=schedule.court)
    if request.method == "POST":
        if form.is_valid():
            candidate = form.save(commit=False)
            if not _schedule_change_preserves_reservations(
                schedule.court, replaced=schedule, candidate=candidate
            ):
                form.add_error(None, "El cambio dejaría una reserva futura fuera del horario operativo.")
            else:
                candidate.save()
                messages.success(request, "El horario fue actualizado correctamente.")
                return redirect("courts:admin_horarios_cancha", cancha_id=schedule.court_id)
        messages.error(request, "No fue posible actualizar el horario; revisa los datos.")
    return render(request, "courts/admin_form_horario.html", {
        "form": form, "court": schedule.court, "schedule": schedule, "editing": True,
    })


@admin_required
@require_POST
@transaction.atomic
def admin_eliminar_horario(request, horario_id):
    schedule = get_object_or_404(
        CourtSchedule.objects.select_for_update().select_related("court", "court__venue"),
        pk=horario_id,
        court__in=courts_for_user(request.user),
    )
    court = Court.objects.select_for_update().get(pk=schedule.court_id)
    schedule.court = court
    if not _schedule_change_preserves_reservations(court, replaced=schedule):
        messages.error(
            request,
            "No se puede eliminar el horario porque protege una reserva futura.",
        )
    else:
        schedule.delete()
        messages.success(request, "El horario fue eliminado correctamente.")
    return redirect("courts:admin_horarios_cancha", cancha_id=court.pk)
