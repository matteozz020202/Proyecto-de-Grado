import base64
from xml.etree import ElementTree
from django.contrib.auth import get_user_model
from django.contrib.staticfiles import finders
from django.test import TestCase, SimpleTestCase
from django.urls import reverse
from courts.models import Venue, Court


class BrandingPresentationTests(TestCase):
    def setUp(self):
        self.venue=Venue.objects.create(venue_name='Arena de prueba')
        self.court=Court.objects.create(venue=self.venue,court_name='Cancha de prueba',price_per_hour=130000)

    def test_public_auth_and_account_pages_use_new_brand_and_favicon(self):
        pages=['/','/login/','/registro/','/admin/login/','/novedades/','/reservar/',f'/reservar/{self.venue.pk}/canchas/',f'/reservar/cancha/{self.court.pk}/disponibilidad/']
        for path in pages:
            with self.subTest(path=path):
                response=self.client.get(path)
                self.assertContains(response,'Cancha Fija')
                self.assertContains(response,'users/branding/icon.svg')
                self.assertContains(response,'og:site_name')
                self.assertNotRegex(response.content.decode(),r'(?i)cancha[ _-]?lista')
                self.assertNotContains(response,'users/images/logo-')
        user=get_user_model().objects.create_user('branding_user')
        self.client.force_login(user)
        self.assertContains(self.client.get('/perfil/'),'Usuario de Cancha Fija')

    def test_admin_and_technical_admin_share_identity(self):
        admin=get_user_model().objects.create_superuser('branding_admin',password='test')
        self.client.force_login(admin)
        for path in ['/reservas/admin/dashboard/','/reservas/admin/reservas/','/gestion/promociones/','/gestion/publicaciones/','/perfil/','/admin/']:
            response=self.client.get(path)
            self.assertContains(response,'Cancha Fija')
            self.assertContains(response,'users/branding/icon.svg')
            self.assertNotRegex(response.content.decode(),r'(?i)cancha[ _-]?lista')


class BrandAssetTests(SimpleTestCase):
    def test_svg_views_embed_official_originals_without_local_paths(self):
        ns={'svg':'http://www.w3.org/2000/svg'}
        for name,source in [('logo-horizontal.svg','wordmark-source.png'),('logo-auth.svg','wordmark-source.png'),('icon.svg','icon-source.png')]:
            with self.subTest(name=name):
                from pathlib import Path
                content=Path(finders.find('users/branding/'+name)).read_text()
                root=ElementTree.fromstring(content)
                encoded=root.find('svg:image',ns).get('href').split(',',1)[1]
                self.assertEqual(base64.b64decode(encoded),Path(finders.find('users/branding/'+source)).read_bytes())
                self.assertNotIn('/Users/',content)
                self.assertNotIn('file://',content)
                self.assertIn('viewBox',root.attrib)

