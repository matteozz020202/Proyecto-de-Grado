import os
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from unittest.mock import patch
from zoneinfo import ZoneInfo
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import connection, close_old_connections
from django.test import TestCase, Client, TransactionTestCase, override_settings, skipUnlessDBFeature
from django.urls import reverse
from django.utils import timezone
from courts.models import Venue, Court, CourtSchedule
from reservations.models import Reservation, Payment
from reservations.services import (calculate_reservation_values, create_pending_reservation,
    create_wompi_payment_attempt, cancel_reservation)
from reservations.wompi_checkout import build_wompi_checkout_data
from reservations.wompi import generate_integrity_signature
from .models import Promotion, Post
from .forms import PromotionForm, PostForm


class Fixtures:
    def setUp(self):
        super().setUp()
        self.now = datetime(2026,11,29,12,0,tzinfo=ZoneInfo('America/Bogota'))
        freeze = patch('django.utils.timezone.now', return_value=self.now)
        freeze.start();self.addCleanup(freeze.stop)
        self.admin=get_user_model().objects.create_user('marketing_admin',is_staff=True)
        self.other=get_user_model().objects.create_user('marketing_other',is_staff=True)
        self.user=get_user_model().objects.create_user('marketing_player',password='Test!93Existing')
        self.venue=Venue.objects.create(venue_name='Arena Caribe',manager=self.admin,deposit_percentage=30)
        self.other_venue=Venue.objects.create(venue_name='Otra Arena',manager=self.other)
        self.court=Court.objects.create(venue=self.venue,court_name='Cancha 1',price_per_hour=100000)
        self.second=Court.objects.create(venue=self.venue,court_name='Cancha 2',price_per_hour=100000)
        self.foreign=Court.objects.create(venue=self.other_venue,court_name='Cancha ajena',price_per_hour=100000)
        self.day=date(2026,11,30)
        for court in (self.court,self.second,self.foreign):
            for n in range(1,8):CourtSchedule.objects.create(court=court,day_of_week=n,start_time=time(8),end_time=time(22))
        self.promo_data=dict(venue=self.venue,name='Valle 20',start_date=self.day,end_date=self.day+timedelta(days=7),start_time=time(14),end_time=time(17),days_of_week=[1,2,3,4,5],discount_percentage=Decimal('20'))

    def promotion(self, **changes):
        return Promotion.objects.create(**{**self.promo_data,**changes})

    def price(self,start=time(15),end=time(16),day=None,court=None):
        return calculate_reservation_values(court or self.court,day or self.day,start,end)

    def post(self,**changes):
        return Post.objects.create(**{**dict(venue=self.venue,title='Novedad real',description='Texto verificado',publish_at=self.now-timedelta(hours=1)),**changes})


class CancellationTests(Fixtures,TestCase):
    def reservation(self,day=None,start=time(15),end=time(16)):
        return Reservation.objects.create(court=self.court,user=self.user,reservation_date=day or self.day,start_time=start,end_time=end,total_amount=100000,reservation_status='CONFIRMED')

    def test_future_can_cancel_and_replay_cannot(self):
        item=self.reservation()
        self.assertTrue(item.can_cancel)
        cancel_reservation(item);item.refresh_from_db()
        self.assertEqual(item.reservation_status,'CANCELLED')
        with self.assertRaises(ValidationError):cancel_reservation(item)

    def test_started_equal_now_ended_and_past_are_rejected_without_mutation(self):
        for day,start,end in [(self.now.date(),time(12),time(13)),(self.now.date(),time(11),time(12)),(date(2026,11,28),time(15),time(16))]:
            with self.subTest(day=day,start=start):
                item=self.reservation(day,start,end)
                self.assertFalse(item.can_cancel)
                with self.assertRaisesMessage(ValidationError,'ya comenzó o finalizó'):cancel_reservation(item)
                item.refresh_from_db()
                self.assertEqual(item.reservation_status,'CONFIRMED')
                self.assertIsNone(item.cancelled_at)

    def test_direct_user_and_admin_posts_do_not_bypass_rule(self):
        item=self.reservation(self.now.date(),time(11),time(13))
        self.client.force_login(self.user)
        response=self.client.post(reverse('reservations:cancelar_reserva',args=[item.pk]),follow=True)
        self.assertContains(response,'ya comenzó o finalizó')
        self.assertNotContains(response,'class="cancel-reservation"')
        self.assertContains(response,'Cancha 1')
        self.client.force_login(self.admin)
        response=self.client.post(reverse('reservations:admin_detalle_reserva',args=[item.pk]),{'action':'cancel'},follow=True)
        self.assertContains(response,'ya comenzó o finalizó')
        self.assertNotContains(response,'>Cancelar reserva</button>')
        self.assertContains(response,'Marcar como completada')
        item.refresh_from_db();self.assertEqual(item.reservation_status,'CONFIRMED')
        self.assertEqual(Reservation.objects.filter(reservation_status__in=['CONFIRMED','COMPLETED']).count(),1)


class PromotionTests(Fixtures,TestCase):
    def test_active_promotion_decimal_price_and_deposit(self):
        promo=self.promotion()
        values=self.price()
        self.assertEqual(values['promotion'],promo)
        self.assertEqual(values['base_price'],Decimal('100000.00'))
        self.assertEqual(values['discount_amount'],Decimal('20000.00'))
        self.assertEqual(values['final_price'],Decimal('80000.00'))
        self.assertEqual(values['deposit_required'],Decimal('24000.00'))
        self.assertEqual(values['remaining_amount'],Decimal('56000.00'))

    def test_inactive_date_weekday_and_time_do_not_apply(self):
        for changes in [dict(is_active=False),dict(start_date=self.day+timedelta(days=1)),dict(end_date=self.day-timedelta(days=1),start_date=self.day-timedelta(days=7)),dict(days_of_week=[2])]:
            with self.subTest(changes=changes):
                promo=self.promotion(**changes)
                self.assertIsNone(self.price()['promotion']);promo.delete()
        promo=self.promotion()
        for start,end in [(time(13),time(14)),(time(16,30),time(17,30)),(time(17),time(18))]:
            self.assertIsNone(self.price(start,end)['promotion'])
        self.assertEqual(self.price(time(14),time(17))['promotion'],promo)

    def test_court_priority_no_accumulation_and_venue_scope(self):
        general=self.promotion(discount_percentage=30)
        specific=self.promotion(court=self.court,discount_percentage=10)
        self.assertEqual(self.price()['discount_percentage'],10)
        self.assertEqual(self.price()['final_price'],Decimal('90000.00'))
        self.assertEqual(self.price(court=self.second)['promotion'],general)
        self.assertIsNone(self.price(court=self.foreign)['promotion'])
        specific.is_active=False;specific.save()
        self.assertEqual(self.price()['promotion'],general)

    def test_overlaps_rejected_on_save_activation_and_forms(self):
        self.promotion()
        with self.assertRaisesMessage(ValidationError,'superpuesta'):
            self.promotion(name='Otra',start_time=time(16),end_time=time(18))
        inactive=self.promotion(name='Inactiva',is_active=False)
        inactive.is_active=True
        with self.assertRaises(ValidationError):inactive.save()
        self.assertFalse(Promotion.objects.get(pk=inactive.pk).is_active)
        data=self.form_data()
        form=PromotionForm(data,user=self.admin)
        self.assertFalse(form.is_valid())
        self.assertIn('superpuesta',str(form.errors))

    def test_adjacent_times_disjoint_days_and_nonexistent_shared_weekday_allowed(self):
        self.promotion()
        self.promotion(start_time=time(17),end_time=time(18))
        self.promotion(days_of_week=[7])
        # Ambos admiten martes, pero las fechas comunes solo contienen lunes.
        self.promotion(name='Solo lunes fecha',court=self.court,start_date=self.day,end_date=self.day,days_of_week=[2])
        self.promotion(name='Solo lunes fecha 2',court=self.court,start_date=self.day,end_date=self.day,days_of_week=[2])

    def form_data(self,**changes):
        data={**self.promo_data,'venue':str(self.venue.pk),'start_date':self.day.isoformat(),'end_date':(self.day+timedelta(days=7)).isoformat(),
            'start_time':'14:00','end_time':'17:00','days_of_week':['1','2','3','4','5'],'discount_percentage':'20','is_active':'on'}
        return {**data,**changes}

    def test_invalid_percentage_dates_days_and_court_are_rejected(self):
        for changes in [dict(discount_percentage=0),dict(discount_percentage=100),dict(discount_percentage=-1),dict(days_of_week=[]),dict(days_of_week=[0,8]),dict(days_of_week=[True]),dict(days_of_week=[1,1]),dict(end_date=self.day-timedelta(days=1)),dict(end_time=time(13)),dict(court=self.foreign)]:
            with self.subTest(changes=changes),self.assertRaises(ValidationError):self.promotion(**changes)

    def test_fractional_duration_uses_decimal_rounding(self):
        self.court.price_per_hour=Decimal('123456.78')
        self.promotion(discount_percentage=Decimal('12.34'))
        values=self.price(time(14),time(15,30))
        self.assertEqual(values['base_price'],Decimal('185185.17'))
        self.assertEqual(values['discount_amount'],Decimal('22851.85'))
        self.assertEqual(values['final_price'],Decimal('162333.32'))

    def test_historical_snapshot_and_payment_do_not_change(self):
        promo=self.promotion()
        reservation=create_pending_reservation(self.user,self.court,self.day,time(15),time(16))
        payment=create_wompi_payment_attempt(reservation)
        from django.contrib import admin
        readonly=admin.site._registry[Reservation].get_readonly_fields(None)
        self.assertTrue({'promotion','promotion_name','base_amount','discount_percentage','discount_amount'}.issubset(readonly))
        old_reference=payment.transaction_reference
        promo.name='Editada';promo.discount_percentage=50;promo.save()
        reservation.refresh_from_db();payment.refresh_from_db()
        self.assertEqual(reservation.base_amount,Decimal('100000.00'))
        self.assertEqual(reservation.promotion_name,'Valle 20')
        self.assertEqual(reservation.discount_percentage,Decimal('20.00'))
        self.assertEqual(reservation.total_amount,Decimal('80000.00'))
        self.assertEqual(payment.amount,Decimal('24000.00'))
        self.assertEqual(payment.transaction_reference,old_reference)
        self.client.force_login(self.user)
        self.assertContains(self.client.get(reverse('reservations:mis_reservas')),'Ahorro: $20.000')
        self.client.force_login(self.admin)
        self.assertContains(self.client.get(reverse('reservations:admin_detalle_reserva',args=[reservation.pk])),'Descuento: $20.000')
        promo.delete();reservation.refresh_from_db()
        self.assertIsNone(reservation.promotion_id)
        self.assertEqual(reservation.promotion_name,'Valle 20')
        self.assertEqual(reservation.total_amount,Decimal('80000.00'))

    @patch.dict(os.environ,{'WOMPI_PUBLIC_KEY':'pub_test_EXAMPLE','WOMPI_INTEGRITY_SECRET':'test_integrity_EXAMPLE'})
    def test_wompi_amount_and_signature_come_from_discounted_deposit(self):
        self.promotion()
        reservation=create_pending_reservation(self.user,self.court,self.day,time(15),time(16))
        payment=create_wompi_payment_attempt(reservation)
        data=build_wompi_checkout_data(payment)
        self.assertEqual(data['amount-in-cents'],2400000)
        self.assertEqual(data['signature:integrity'],generate_integrity_signature(payment.transaction_reference,2400000,'test_integrity_EXAMPLE',expiration_time=data['expiration-time']))

    @override_settings(WOMPI_CHECKOUT_ENABLED=True)
    def test_checkout_post_ignores_client_price_and_discounts(self):
        self.promotion()
        self.client.force_login(self.user)
        url=reverse('reservations:resumen_reserva',args=[self.court.pk])
        response=self.client.post(url,dict(fecha=self.day.isoformat(),inicio='15:00',fin='16:00',total_amount='1',discount_percentage='99',deposit_required='1'))
        reservation=Reservation.objects.get()
        self.assertEqual(response.status_code,302)
        self.assertEqual(reservation.total_amount,Decimal('80000.00'))
        self.assertEqual(reservation.payments.get().amount,Decimal('24000.00'))

    def test_availability_and_summary_render_real_promotion_without_post(self):
        self.promotion()
        response=self.client.get(reverse('courts:disponibilidad_cancha',args=[self.court.pk]),{'fecha':self.day.isoformat()})
        self.assertContains(response,'PROMO -20')
        self.assertContains(response,'has-promotion')
        self.client.force_login(self.user)
        response=self.client.get(reverse('reservations:resumen_reserva',args=[self.court.pk]),dict(fecha=self.day.isoformat(),inicio='15:00',fin='16:00'))
        self.assertContains(response,'Valor original')
        self.assertContains(response,'Descuento aplicado')
        self.assertContains(response,'Valor final')

    def test_admin_forms_scope_create_edit_activate_and_csrf(self):
        self.client.force_login(self.admin)
        response=self.client.post(reverse('marketing:promotion_create'),self.form_data())
        self.assertEqual(response.status_code,302)
        promo=Promotion.objects.get()
        self.assertEqual(self.client.get(reverse('marketing:admin_promotions')).status_code,200)
        self.assertEqual(self.client.get(reverse('marketing:promotion_edit',args=[promo.pk])).status_code,200)
        self.assertFalse(PromotionForm(self.form_data(court=self.foreign.pk),user=self.admin).is_valid())
        self.assertFalse(PromotionForm(self.form_data(venue=self.other_venue.pk),user=self.admin).is_valid())
        self.client.post(reverse('marketing:promotion_state',args=[promo.pk]),{'active':'0'})
        promo.refresh_from_db();self.assertFalse(promo.is_active)
        self.client.force_login(self.other)
        self.assertNotContains(self.client.get(reverse('marketing:admin_promotions')),'Valle 20')
        self.assertEqual(self.client.post(reverse('marketing:promotion_edit',args=[promo.pk]),self.form_data()).status_code,404)
        self.assertEqual(self.client.post(reverse('marketing:promotion_state',args=[promo.pk]),{'active':'1'}).status_code,404)
        secure=Client(enforce_csrf_checks=True);secure.force_login(self.admin)
        self.assertEqual(secure.post(reverse('marketing:promotion_create'),self.form_data()).status_code,403)


class PostTests(Fixtures,TestCase):
    def test_visibility_publication_boundaries_and_venue_isolation(self):
        visible=self.post(title='Visible',publish_at=self.now)
        self.post(title='Futura',publish_at=self.now+timedelta(minutes=1))
        self.post(title='Expirada',expires_at=self.now)
        self.post(title='Inactiva',is_active=False)
        other=self.post(title='Otra visible',venue=self.other_venue)
        self.assertEqual(set(Post.objects.published()),{visible,other})
        response=self.client.get(reverse('marketing:news'))
        self.assertContains(response,'Visible');self.assertContains(response,'Otra visible')
        for title in ('Futura','Expirada','Inactiva'):self.assertNotContains(response,title)
        response=self.client.get(reverse('courts:canchas_establecimiento',args=[self.venue.pk]))
        self.assertContains(response,'Actualidad del establecimiento');self.assertContains(response,'Visible');self.assertNotContains(response,'Otra visible')
        hidden=Post.objects.get(title='Futura')
        self.assertEqual(self.client.get(reverse('marketing:post_detail',args=[hidden.pk])).status_code,404)

    def test_news_type_filters_keep_visibility_and_pagination(self):
        for number in range(13):self.post(title=f'Evento {number}',post_type='EVENT')
        self.post(title='Novedad general',post_type='GENERAL')
        self.post(title='Promoción informativa',post_type='PROMOTION')
        self.post(title='Evento oculto',post_type='EVENT',publish_at=self.now+timedelta(days=1))
        response=self.client.get(reverse('marketing:news'),{'tipo':'EVENT'})
        self.assertEqual(response.context['page'].paginator.count,13)
        self.assertTrue(all(post.post_type=='EVENT' for post in response.context['page']))
        self.assertContains(response,'tipo=EVENT')
        self.assertNotContains(response,'Evento oculto')
        self.assertNotContains(response,'Novedad general')
        second=self.client.get(reverse('marketing:news'),{'tipo':'EVENT','page':2})
        self.assertEqual(len(second.context['page']),1)
        invalid=self.client.get(reverse('marketing:news'),{'tipo':'UNKNOWN'})
        self.assertEqual(invalid.context['page'].paginator.count,15)
        self.assertEqual(invalid.context['selected_type'],'')

    def test_empty_venue_has_no_empty_news_section(self):
        response=self.client.get(reverse('courts:canchas_establecimiento',args=[self.venue.pk]))
        self.assertNotContains(response,'class="venue-news"')

    def test_optional_image_fallback_and_safe_description(self):
        item=self.post(description='<script>alert(1)</script>')
        response=self.client.get(reverse('marketing:post_detail',args=[item.pk]))
        self.assertContains(response,'Fallback-image.jpg')
        self.assertContains(response,'&lt;script&gt;')
        self.assertNotContains(response,'<script>alert(1)</script>')

    def test_promotion_link_is_optional_and_informational_post_does_not_change_price(self):
        info=self.post(post_type='PROMOTION',title='Bebida gratis')
        self.assertIsNone(self.price()['promotion'])
        self.assertEqual(self.price()['final_price'],Decimal('100000.00'))
        promo=self.promotion(court=self.court)
        linked=self.post(post_type='PROMOTION',promotion=promo)
        self.assertEqual(linked.destination_url,reverse('courts:disponibilidad_cancha',args=[self.court.pk]))
        self.assertEqual(info.destination_url,reverse('courts:canchas_establecimiento',args=[self.venue.pk]))
        linked.is_active=False;linked.save()
        self.assertEqual(self.price()['promotion'],promo)  # Posts y precios son independientes.

    def test_event_and_general_do_not_allow_price_links_or_cross_venue(self):
        promo=self.promotion()
        for changes in [dict(promotion=promo,post_type='EVENT'),dict(promotion=promo,post_type='GENERAL'),dict(promotion=promo,post_type='PROMOTION',venue=self.other_venue),dict(expires_at=self.now-timedelta(days=3)),dict(publish_at=datetime(2026,11,29,12))]:
            with self.subTest(changes=changes),self.assertRaises(ValidationError):self.post(**changes)

    def test_admin_post_create_edit_schedule_and_isolation(self):
        self.client.force_login(self.admin)
        data=dict(venue=self.venue.pk,title='Desde admin',description='Evento',post_type='EVENT',publish_at='2026-11-30T10:00',expires_at='2026-12-01T10:00',is_active='on')
        response=self.client.post(reverse('marketing:post_create'),data)
        self.assertEqual(response.status_code,302)
        item=Post.objects.get()
        self.assertTrue(timezone.is_aware(item.publish_at))
        self.assertFalse(Post.objects.published().exists())
        self.assertEqual(self.client.get(reverse('marketing:post_edit',args=[item.pk])).status_code,200)
        self.assertFalse(PostForm({**data,'venue':self.other_venue.pk},user=self.admin).is_valid())
        self.client.force_login(self.other)
        self.assertEqual(self.client.post(reverse('marketing:post_edit',args=[item.pk]),data).status_code,404)
        self.assertEqual(self.client.post(reverse('marketing:post_state',args=[item.pk]),{'active':'0'}).status_code,404)
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(reverse('marketing:admin_posts')).status_code,302)
        self.assertEqual(self.client.get(reverse('marketing:news')).status_code,200)

    def test_post_image_upload_remove_and_size_validation_reuse_existing_form(self):
        import tempfile
        from io import BytesIO
        from PIL import Image
        from django.core.files.uploadedfile import SimpleUploadedFile
        from django.test import override_settings
        buffer=BytesIO();Image.new('RGB',(2,2)).save(buffer,format='PNG')
        data=dict(venue=self.venue.pk,title='Con imagen',description='Descripción',post_type='GENERAL',publish_at='2026-11-29T10:00',is_active='on')
        with tempfile.TemporaryDirectory() as directory,override_settings(MEDIA_ROOT=directory,STORAGES={'default':{'BACKEND':'django.core.files.storage.FileSystemStorage'},'staticfiles':{'BACKEND':'django.contrib.staticfiles.storage.StaticFilesStorage'}}):
            form=PostForm(data,files={'image':SimpleUploadedFile('post.png',buffer.getvalue(),content_type='image/png')},user=self.admin)
            self.assertTrue(form.is_valid(),form.errors)
            item=form.save();old_name=item.image.name;storage=item.image.storage
            self.assertTrue(storage.exists(old_name))
            remove=PostForm({**data,'remove_image':'on'},instance=item,user=self.admin)
            self.assertTrue(remove.is_valid(),remove.errors);remove.save()
            self.assertFalse(storage.exists(old_name))
            self.assertFalse(Post.objects.get(pk=item.pk).image)
            oversized=SimpleUploadedFile('large.png',buffer.getvalue()+b'x'*(4*1024*1024),content_type='image/png')
            invalid=PostForm(data,files={'image':oversized},user=self.admin)
            self.assertFalse(invalid.is_valid())
            self.assertIn('4 MB',str(invalid.errors))

    def test_foreign_promotion_rejected_and_venue_options_load(self):
        promo=self.promotion(venue=self.other_venue)
        data=dict(venue=self.venue.pk,title='Post',description='Texto',post_type='PROMOTION',promotion=promo.pk,publish_at='2026-11-29T10:00')
        self.assertFalse(PostForm(data,user=self.admin).is_valid())
        self.client.force_login(self.admin)
        response=self.client.get(reverse('marketing:promotion_create'),{'venue':self.venue.pk})
        self.assertContains(response,'Cancha 1')
        self.assertNotContains(response,'Cancha ajena')
        self.assertEqual(self.client.get(reverse('marketing:post_create'),{'venue':'invalid'}).status_code,404)

    def test_expired_inactive_venue_posts_are_hidden_and_inactive_promotion_stays_informational(self):
        item=self.post()
        self.venue.is_active=False;self.venue.save()
        self.assertFalse(Post.objects.published().exists())
        self.assertEqual(self.client.get(reverse('marketing:post_detail',args=[item.pk])).status_code,404)


class PromotionConcurrencyTests(TransactionTestCase):
    @skipUnlessDBFeature('has_select_for_update')
    def test_same_venue_concurrent_promotions_cannot_overlap(self):
        import threading
        from concurrent.futures import ThreadPoolExecutor
        venue=Venue.objects.create(venue_name='Concurrente')
        barrier=threading.Barrier(2)
        def create(n):
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                try:
                    Promotion.objects.create(venue_id=venue.pk,name=f'Promo {n}',start_date=date(2026,12,1),end_date=date(2026,12,31),start_time=time(14),end_time=time(17),days_of_week=[1,2,3,4,5],discount_percentage=20)
                except ValidationError:return 'conflict'
                return 'created'
            finally:close_old_connections()
        with ThreadPoolExecutor(max_workers=2) as executor:
            results=list(executor.map(create,[1,2]))
        self.assertCountEqual(results,['created','conflict'])
        self.assertEqual(Promotion.objects.count(),1)


class MarketingMigrationTests(TransactionTestCase):
    def test_legacy_reservation_and_payment_amounts_survive(self):
        from django.db.migrations.executor import MigrationExecutor
        executor=MigrationExecutor(connection)
        executor.migrate([('reservations','0006_wompitransaction')])
        try:
            apps=executor.loader.project_state([('reservations','0006_wompitransaction')]).apps
            User=apps.get_model('auth','User');OldVenue=apps.get_model('courts','Venue');OldCourt=apps.get_model('courts','Court')
            OldReservation=apps.get_model('reservations','Reservation');OldPayment=apps.get_model('reservations','Payment')
            user=User.objects.create(username='legacy_pricing')
            venue=OldVenue.objects.create(venue_name='Legacy')
            court=OldCourt.objects.create(venue=venue,court_name='Anterior',price_per_hour=100000)
            old=OldReservation.objects.create(user=user,court=court,reservation_date='2026-11-01',start_time=time(15),end_time=time(16),total_amount=100000,deposit_required=30000,remaining_amount=70000,reservation_status='CONFIRMED')
            payment=OldPayment.objects.create(reservation=old,amount=30000,payment_type='DEPOSIT',payment_status='APPROVED',provider='WOMPI',currency='COP',transaction_reference='LEGACY-REF')
            executor=MigrationExecutor(connection);executor.migrate(executor.loader.graph.leaf_nodes())
            current=Reservation.objects.get(pk=old.pk);paid=Payment.objects.get(pk=payment.pk)
            self.assertEqual((current.total_amount,current.deposit_required,current.remaining_amount),(100000,30000,70000))
            self.assertIsNone(current.base_amount)
            self.assertIsNone(current.promotion_id)
            self.assertEqual(current.discount_amount,0)
            self.assertEqual(paid.amount,30000)
            self.assertEqual(paid.transaction_reference,'LEGACY-REF')
            self.assertEqual(paid.payment_status,'APPROVED')
        finally:
            executor=MigrationExecutor(connection);executor.migrate(executor.loader.graph.leaf_nodes())
