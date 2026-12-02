import os
from datetime import time,timedelta
from decimal import Decimal
from unittest.mock import patch
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from marketing.models import Promotion
from reservations.models import Reservation,Payment
from reservations.services import calculate_reservation_values,create_pending_reservation,create_wompi_payment_attempt
from reservations.wompi_checkout import build_wompi_checkout_data
from reservations.wompi import generate_integrity_signature
from .models import Venue,Court,CourtSchedule
from .forms import VenueForm


class VenueDepositSettingsTests(TestCase):
    def setUp(self):
        U=get_user_model()
        self.admin=U.objects.create_user('deposit_admin',is_staff=True)
        self.other=U.objects.create_user('deposit_other',is_staff=True)
        self.user=U.objects.create_user('deposit_player')
        self.venue=Venue.objects.create(venue_name='Arena propia',city='Barranquilla',address='Calle 1',manager=self.admin)
        self.foreign=Venue.objects.create(venue_name='Arena ajena',manager=self.other)
        self.court=Court.objects.create(venue=self.venue,court_name='Cancha',price_per_hour=100000)
        self.day=timezone.localdate()+timedelta(days=2)
        CourtSchedule.objects.create(court=self.court,day_of_week=self.day.isoweekday(),start_time=time(8),end_time=time(22))
        self.client.force_login(self.admin)
        self.url=reverse('courts:admin_editar_establecimiento',args=[self.venue.pk])
        self.data=dict(venue_name='Arena propia',city='Barranquilla',address='Calle 1',deposit_percentage='25')

    def promotion(self):
        return Promotion.objects.create(venue=self.venue,name='Descuento 20',start_date=self.day,end_date=self.day,start_time=time(14),end_time=time(20),days_of_week=[self.day.isoweekday()],discount_percentage=20)

    def values(self):
        return calculate_reservation_values(Court.objects.select_related('venue').get(pk=self.court.pk),self.day,time(15),time(16))

    def test_creation_and_default_are_supported_by_existing_form(self):
        self.assertEqual(Venue._meta.get_field('deposit_percentage').get_default(),30)
        self.assertEqual(VenueForm()['deposit_percentage'].value(),30)
        form=VenueForm(self.data)
        self.assertTrue(form.is_valid(),form.errors)
        venue=form.save(commit=False);venue.manager=self.admin;venue.save()
        self.assertEqual(venue.deposit_percentage,Decimal('25'))
        self.assertEqual(venue.manager_id,self.admin.pk)

    def test_edit_exposes_field_and_keeps_owner(self):
        response=self.client.get(self.url)
        self.assertContains(response,'Configuración de reservas y pagos')
        self.assertContains(response,'Porcentaje de abono requerido (%)')
        self.assertContains(response,'name="deposit_percentage"')
        response=self.client.post(self.url,{**self.data,'manager':self.other.pk})
        self.assertEqual(response.status_code,302)
        self.venue.refresh_from_db()
        self.assertEqual(self.venue.deposit_percentage,25)
        self.assertEqual(self.venue.manager_id,self.admin.pk)

    def test_invalid_values_rejected_by_form_model_and_http(self):
        for value in ['0','0.99','-1','100.01','101','bad','']:
            with self.subTest(value=value):
                form=VenueForm({**self.data,'deposit_percentage':value},instance=self.venue)
                self.assertFalse(form.is_valid())
                self.assertIn('deposit_percentage',form.errors)
                response=self.client.post(self.url,{**self.data,'deposit_percentage':value})
                self.assertEqual(response.status_code,200)
                self.venue.refresh_from_db();self.assertEqual(self.venue.deposit_percentage,30)
        for value in [Decimal('0'),Decimal('100.01')]:
            self.venue.deposit_percentage=value
            with self.assertRaises(ValidationError):self.venue.full_clean()

    def test_valid_boundaries_and_decimal_percentage(self):
        for value in ['1','100','33.33']:
            form=VenueForm({**self.data,'deposit_percentage':value},instance=self.venue)
            self.assertTrue(form.is_valid(),form.errors)
            form.save()
            self.assertEqual(self.values()['deposit_required'],(Decimal('100000')*Decimal(value)/100).quantize(Decimal('.01')))
        self.assertEqual(self.values()['remaining_amount'],Decimal('66670.00'))
        self.venue.deposit_percentage=100;self.venue.save()
        self.assertEqual(self.values()['remaining_amount'],0)

    def test_legacy_post_without_field_preserves_value_instead_of_resetting(self):
        self.venue.deposit_percentage=45;self.venue.save()
        data={k:v for k,v in self.data.items() if k!='deposit_percentage'}
        self.assertEqual(self.client.post(self.url,data).status_code,302)
        self.venue.refresh_from_db();self.assertEqual(self.venue.deposit_percentage,45)
        form=VenueForm(data)
        self.assertTrue(form.is_valid(),form.errors)
        self.assertEqual(form.cleaned_data['deposit_percentage'],30)

    def test_foreign_and_nonadmin_edits_do_not_change_percentage(self):
        url=reverse('courts:admin_editar_establecimiento',args=[self.foreign.pk])
        self.assertEqual(self.client.post(url,self.data).status_code,404)
        self.foreign.refresh_from_db();self.assertEqual(self.foreign.deposit_percentage,30)
        self.client.force_login(self.user)
        self.assertEqual(self.client.post(self.url,self.data).status_code,302)
        self.venue.refresh_from_db();self.assertEqual(self.venue.deposit_percentage,30)

    def test_service_rejects_invalid_configuration_even_if_written_without_validation(self):
        for value in [0,101]:
            Venue.objects.filter(pk=self.venue.pk).update(deposit_percentage=value)
            with self.assertRaises(ValidationError):self.values()
            with self.assertRaises(ValidationError):
                create_pending_reservation(self.user,self.court,self.day,time(15),time(16))
        self.assertFalse(Reservation.objects.exists())
        self.assertFalse(Payment.objects.exists())

    def test_percentage_is_applied_after_promotion_and_shown_in_summary(self):
        self.promotion()
        self.client.post(self.url,self.data)
        values=self.values()
        self.assertEqual(values['base_price'],100000)
        self.assertEqual(values['final_price'],80000)
        self.assertEqual(values['deposit_required'],20000)
        self.assertEqual(values['remaining_amount'],60000)
        self.client.force_login(self.user)
        response=self.client.get(reverse('reservations:resumen_reserva',args=[self.court.pk]),{'fecha':self.day.isoformat(),'inicio':'15:00','fin':'16:00'})
        self.assertEqual(response.context['valores']['deposit_percentage'],25)
        self.assertContains(response,'Saldo pendiente por pagar en el establecimiento')
        self.assertContains(response,'$20.000')
        self.assertContains(response,'$60.000')

    @patch.dict(os.environ,{'WOMPI_PUBLIC_KEY':'pub_test_EXAMPLE','WOMPI_INTEGRITY_SECRET':'test_integrity_EXAMPLE'})
    def test_existing_reservation_payment_and_checkout_stay_unchanged(self):
        self.promotion()
        old=create_pending_reservation(self.user,self.court,self.day,time(15),time(16))
        payment=create_wompi_payment_attempt(old)
        previous=build_wompi_checkout_data(payment)
        old_reference=payment.transaction_reference
        self.client.post(self.url,{**self.data,'deposit_percentage':'50'})
        old.refresh_from_db();payment.refresh_from_db()
        self.assertEqual((old.total_amount,old.deposit_required,old.remaining_amount),(80000,24000,56000))
        self.assertEqual(payment.amount,24000)
        self.assertEqual(payment.transaction_reference,old_reference)
        self.assertEqual(build_wompi_checkout_data(payment),previous)
        new=create_pending_reservation(self.user,self.court,self.day,time(16),time(17))
        new_payment=create_wompi_payment_attempt(new)
        checkout=build_wompi_checkout_data(new_payment)
        self.assertEqual(new.total_amount,80000)
        self.assertEqual(new.deposit_required,40000)
        self.assertEqual(checkout['amount-in-cents'],4000000)
        self.assertEqual(checkout['signature:integrity'],generate_integrity_signature(new_payment.transaction_reference,4000000,'test_integrity_EXAMPLE',expiration_time=checkout['expiration-time']))

    def test_native_admin_creation_uses_the_same_field_and_validation(self):
        superuser=get_user_model().objects.create_superuser('deposit_super',password='test')
        self.client.force_login(superuser)
        data={**self.data,'venue_name':'Alta con abono','manager':self.admin.pk,'is_active':'on','courts-TOTAL_FORMS':'0','courts-INITIAL_FORMS':'0','courts-MIN_NUM_FORMS':'0','courts-MAX_NUM_FORMS':'1000','_save':'Guardar'}
        response=self.client.post(reverse('admin:courts_venue_add'),data)
        self.assertEqual(response.status_code,302)
        self.assertEqual(Venue.objects.get(venue_name='Alta con abono').deposit_percentage,25)
        response=self.client.post(reverse('admin:courts_venue_add'),{**data,'venue_name':'Inválida','deposit_percentage':'0'})
        self.assertEqual(response.status_code,200)
        self.assertFalse(Venue.objects.filter(venue_name='Inválida').exists())
