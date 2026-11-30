from datetime import time, timedelta
from decimal import Decimal
from django.core.exceptions import ValidationError
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from reservations.models import Reservation
from reservations.services import create_pending_reservation, get_availability
from .models import Court,CourtSchedule,Venue

User=get_user_model()


class AdminCourtManagementTests(TestCase):
    def setUp(self):
        group=Group.objects.create(name="Administrador")

        self.admin1=User.objects.create_user(username="admin1",password="123456")
        self.admin2=User.objects.create_user(username="admin2",password="123456")
        self.superuser=User.objects.create_superuser(username="superadmin",password="123456")

        self.admin1.groups.add(group)
        self.admin2.groups.add(group)

        self.venue1=Venue.objects.create(
            venue_name="Establecimiento Admin 1",
            city="Barranquilla",
            address="Calle 1",
            manager=self.admin1
        )

        self.venue2=Venue.objects.create(
            venue_name="Establecimiento Admin 2",
            city="Barranquilla",
            address="Calle 2",
            manager=self.admin2
        )

        self.court1=Court.objects.create(
            venue=self.venue1,
            court_name="Cancha Admin 1",
            price_per_hour=Decimal("50000"),
            description="Cancha del primer administrador"
        )

        self.court2=Court.objects.create(
            venue=self.venue2,
            court_name="Cancha Admin 2",
            price_per_hour=Decimal("60000"),
            description="Cancha del segundo administrador"
        )

    def test_admin_solo_ve_sus_establecimientos(self):
        self.client.force_login(self.admin1)
        response=self.client.get(reverse("courts:admin_canchas"))

        self.assertEqual(response.status_code,200)
        self.assertContains(response,self.venue1.venue_name)
        self.assertNotContains(response,self.venue2.venue_name)

    def test_admin_puede_editar_su_establecimiento(self):
        self.client.force_login(self.admin1)

        response=self.client.post(
            reverse("courts:admin_editar_establecimiento",args=[self.venue1.pk]),
            {
                "venue_name":"Establecimiento actualizado",
                "city":"Barranquilla",
                "address":"Carrera 50"
            }
        )

        self.assertRedirects(response,reverse("courts:admin_canchas"))
        self.venue1.refresh_from_db()
        self.assertEqual(self.venue1.venue_name,"Establecimiento actualizado")
        self.assertEqual(self.venue1.address,"Carrera 50")

    def test_admin_no_puede_editar_establecimiento_ajeno(self):
        self.client.force_login(self.admin1)

        response=self.client.get(
            reverse("courts:admin_editar_establecimiento",args=[self.venue2.pk])
        )

        self.assertEqual(response.status_code,404)

    def test_admin_puede_editar_su_cancha(self):
        self.client.force_login(self.admin1)

        response=self.client.post(
            reverse("courts:admin_editar_cancha",args=[self.court1.pk]),
            {
                "court_name":"Cancha actualizada",
                "price_per_hour":"75000",
                "description":"Nueva descripción"
            }
        )

        self.assertRedirects(response,reverse("courts:admin_canchas"))
        self.court1.refresh_from_db()
        self.assertEqual(self.court1.court_name,"Cancha actualizada")
        self.assertEqual(self.court1.price_per_hour,Decimal("75000"))

    def test_admin_no_puede_editar_cancha_ajena(self):
        self.client.force_login(self.admin1)

        response=self.client.get(
            reverse("courts:admin_editar_cancha",args=[self.court2.pk])
        )

        self.assertEqual(response.status_code,404)

    def test_superusuario_puede_editar_cualquier_establecimiento(self):
        self.client.force_login(self.superuser)

        response=self.client.get(
            reverse("courts:admin_editar_establecimiento",args=[self.venue2.pk])
        )

        self.assertEqual(response.status_code,200)

    def test_superusuario_puede_editar_cualquier_cancha(self):
        self.client.force_login(self.superuser)

        response=self.client.get(
            reverse("courts:admin_editar_cancha",args=[self.court2.pk])
        )

        self.assertEqual(response.status_code,200)


class CourtManagementCP08Tests(TestCase):
    def setUp(self):
        group = Group.objects.create(name="Administrador")
        self.admin = User.objects.create_user(username="manager", password="test")
        self.other_admin = User.objects.create_user(username="other", password="test")
        self.normal = User.objects.create_user(username="normal", password="test")
        self.superuser = User.objects.create_superuser(username="root", password="test")
        self.admin.groups.add(group)
        self.other_admin.groups.add(group)
        self.venue = Venue.objects.create(venue_name="Propio", manager=self.admin)
        self.other_venue = Venue.objects.create(venue_name="Ajeno", manager=self.other_admin)
        self.court = Court.objects.create(
            venue=self.venue, court_name="Principal", price_per_hour=Decimal("50000")
        )
        self.other_court = Court.objects.create(
            venue=self.other_venue, court_name="Ajena", price_per_hour=Decimal("50000")
        )
        self.future_day = timezone.localdate() + timedelta(days=7)

    def court_data(self, **overrides):
        data = {"court_name": "Cancha nueva", "price_per_hour": "65000", "description": "Cubierta"}
        data.update(overrides)
        return data

    def schedule_data(self, **overrides):
        data = {
            "day_of_week": self.future_day.isoweekday(),
            "start_time": "08:00",
            "end_time": "12:00",
            "slot_duration_minutes": "60",
            "is_active": "on",
        }
        data.update(overrides)
        return data

    def protected_reservation(self, court=None, status="CONFIRMED", reservation_date=None):
        return Reservation.objects.create(
            court=court or self.court,
            user=self.normal,
            reservation_date=reservation_date or self.future_day,
            start_time=time(9),
            end_time=time(10),
            total_amount=Decimal("50000"),
            deposit_required=Decimal("15000"),
            remaining_amount=Decimal("35000"),
            reservation_status=status,
        )

    def test_admin_crea_cancha_solo_en_establecimiento_autorizado(self):
        self.client.force_login(self.admin)
        response = self.client.post(
            reverse("courts:admin_crear_cancha", args=[self.venue.pk]), self.court_data()
        )
        self.assertRedirects(response, reverse("courts:admin_canchas"))
        self.assertTrue(Court.objects.filter(venue=self.venue, court_name="Cancha nueva").exists())
        self.assertEqual(
            self.client.post(reverse("courts:admin_crear_cancha", args=[self.other_venue.pk]), self.court_data()).status_code,
            404,
        )

    def test_usuario_normal_no_crea_cancha_y_superusuario_si(self):
        self.client.force_login(self.normal)
        response = self.client.post(reverse("courts:admin_crear_cancha", args=[self.venue.pk]), self.court_data())
        self.assertEqual(response.status_code, 302)
        self.assertFalse(Court.objects.filter(court_name="Cancha nueva").exists())
        self.client.force_login(self.superuser)
        self.client.post(reverse("courts:admin_crear_cancha", args=[self.other_venue.pk]), self.court_data())
        self.assertTrue(Court.objects.filter(venue=self.other_venue, court_name="Cancha nueva").exists())

    def test_datos_invalidos_no_crean_cancha(self):
        self.client.force_login(self.admin)
        response = self.client.post(
            reverse("courts:admin_crear_cancha", args=[self.venue.pk]),
            self.court_data(price_per_hour="0"),
        )
        self.assertEqual(response.status_code, 200)
        self.assertFormError(response.context["form"], "price_per_hour", "El precio por hora debe ser mayor que cero.")
        self.assertFalse(Court.objects.filter(court_name="Cancha nueva").exists())

    def test_estado_solo_cambia_por_post_y_en_cancha_propia(self):
        self.client.force_login(self.admin)
        url = reverse("courts:admin_cambiar_estado_cancha", args=[self.court.pk])
        self.assertEqual(self.client.get(url).status_code, 405)
        self.court.refresh_from_db()
        self.assertTrue(self.court.is_active)
        self.client.post(url)
        self.court.refresh_from_db()
        self.assertFalse(self.court.is_active)
        self.client.post(url)
        self.court.refresh_from_db()
        self.assertTrue(self.court.is_active)
        self.assertEqual(
            self.client.post(reverse("courts:admin_cambiar_estado_cancha", args=[self.other_court.pk])).status_code,
            404,
        )

    def test_desactivacion_insegura_se_impide_y_no_borra_reserva(self):
        reservation = self.protected_reservation()
        self.client.force_login(self.admin)
        self.client.post(reverse("courts:admin_cambiar_estado_cancha", args=[self.court.pk]))
        self.court.refresh_from_db()
        self.assertTrue(self.court.is_active)
        self.assertTrue(Reservation.objects.filter(pk=reservation.pk).exists())

    def test_cancha_inactiva_rechaza_reserva_en_backend(self):
        CourtSchedule.objects.create(
            court=self.court, day_of_week=self.future_day.isoweekday(), start_time=time(8), end_time=time(12)
        )
        self.court.is_active = False
        self.court.save(update_fields=["is_active"])
        with self.assertRaisesMessage(ValidationError, "La cancha no está activa"):
            create_pending_reservation(self.normal, self.court, self.future_day, time(8), time(9))
        self.assertEqual(get_availability(self.court, self.future_day), [])

    def test_admin_crea_edita_y_elimina_horario_seguro(self):
        self.client.force_login(self.admin)
        create_url = reverse("courts:admin_crear_horario", args=[self.court.pk])
        self.client.post(create_url, self.schedule_data())
        schedule = CourtSchedule.objects.get(court=self.court)
        self.client.post(
            reverse("courts:admin_editar_horario", args=[schedule.pk]),
            self.schedule_data(end_time="13:00"),
        )
        schedule.refresh_from_db()
        self.assertEqual(schedule.end_time, time(13))
        self.client.post(reverse("courts:admin_eliminar_horario", args=[schedule.pk]))
        self.assertFalse(CourtSchedule.objects.filter(pk=schedule.pk).exists())

    def test_horario_invalido_duplicado_y_superpuesto_se_rechaza(self):
        self.client.force_login(self.admin)
        url = reverse("courts:admin_crear_horario", args=[self.court.pk])
        response = self.client.post(url, self.schedule_data(start_time="12:00", end_time="08:00"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(CourtSchedule.objects.count(), 0)
        CourtSchedule.objects.create(
            court=self.court, day_of_week=self.future_day.isoweekday(), start_time=time(8), end_time=time(12)
        )
        response = self.client.post(url, self.schedule_data(start_time="10:00", end_time="13:00"))
        self.assertContains(response, "se superpone")
        self.assertEqual(CourtSchedule.objects.filter(court=self.court).count(), 1)

    def test_no_gestiona_horarios_ajenos(self):
        foreign = CourtSchedule.objects.create(
            court=self.other_court, day_of_week=1, start_time=time(8), end_time=time(12)
        )
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(reverse("courts:admin_horarios_cancha", args=[self.other_court.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("courts:admin_editar_horario", args=[foreign.pk]), self.schedule_data()).status_code, 404)
        self.assertEqual(self.client.post(reverse("courts:admin_eliminar_horario", args=[foreign.pk])).status_code, 404)

    def test_cambio_y_eliminacion_que_afectan_reserva_futura_se_impiden(self):
        schedule = CourtSchedule.objects.create(
            court=self.court, day_of_week=self.future_day.isoweekday(), start_time=time(8), end_time=time(12)
        )
        reservation = self.protected_reservation()
        self.client.force_login(self.admin)
        response = self.client.post(
            reverse("courts:admin_editar_horario", args=[schedule.pk]),
            self.schedule_data(start_time="10:00", end_time="12:00"),
        )
        self.assertContains(response, "dejaría una reserva futura")
        schedule.refresh_from_db()
        self.assertEqual(schedule.start_time, time(8))
        self.client.post(reverse("courts:admin_eliminar_horario", args=[schedule.pk]))
        self.assertTrue(CourtSchedule.objects.filter(pk=schedule.pk).exists())
        self.assertTrue(Reservation.objects.filter(pk=reservation.pk).exists())

    def test_disponibilidad_publica_refleja_horario_creado(self):
        self.client.force_login(self.admin)
        self.client.post(reverse("courts:admin_crear_horario", args=[self.court.pk]), self.schedule_data())
        self.assertEqual(len(get_availability(self.court, self.future_day)), 4)
