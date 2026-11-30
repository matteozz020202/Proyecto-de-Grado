from unittest.mock import patch
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import TestCase
from django.urls import reverse
from .forms import RegistrationForm


class AuthRoleLandingTests(TestCase):
    def signup(self, **changes):
        return {'username':'new_role_player','full_name':'Persona de prueba','email':'role@example.test',
                'password1':'UniquePass!394xy','password2':'UniquePass!394xy',**changes}

    def test_admin_login_ignores_public_personal_and_admin_next(self):
        admin=get_user_model().objects.create_user('role_admin',password='Test!93Existing',is_staff=True)
        for target in ['/novedades/','/','/reservar/','/perfil/','/gestion/promociones/','https://evil.test']:
            with self.subTest(target=target):
                self.client.logout()
                response=self.client.post(reverse('users:login'),{'username':admin.username,'password':'Test!93Existing','next':target})
                self.assertEqual(response.url,reverse('reservations:admin_dashboard'))

    def test_group_admin_and_superuser_have_same_landing(self):
        for username, changes in [('group_role',{}),('super_role',{'is_superuser':True})]:
            user=get_user_model().objects.create_user(username,password='Test!93Existing',**changes)
            if not user.is_superuser:
                group,_=Group.objects.get_or_create(name='Administrador');user.groups.add(group)
            self.client.logout()
            response=self.client.post(reverse('users:login'),{'username':username,'password':'Test!93Existing','next':'/novedades/'})
            self.assertEqual(response.url,reverse('reservations:admin_dashboard'))

    def test_registration_with_trusted_admin_provisioning_lands_on_dashboard(self):
        # No se abre un alta pública de admins: se simula la asignación por un mecanismo confiable.
        original=RegistrationForm.save
        def provision(form,*args,**kwargs):
            user=original(form,*args,**kwargs)
            user.is_staff=True;user.save(update_fields=['is_staff'])
            return user
        with patch('users.views.RegistrationForm.save',autospec=True,side_effect=provision):
            response=self.client.post(reverse('users:register'),self.signup(next='/novedades/'))
        self.assertEqual(response.url,reverse('reservations:admin_dashboard'))

    def test_authenticated_admin_registration_redirects_to_dashboard(self):
        admin=get_user_model().objects.create_user('existing_admin',is_staff=True)
        self.client.force_login(admin)
        self.assertEqual(self.client.get(reverse('users:register'),{'next':'/novedades/'}).url,reverse('reservations:admin_dashboard'))

    def test_user_login_keeps_default_and_valid_public_next(self):
        user=get_user_model().objects.create_user('user_role',password='Test!93Existing')
        self.assertEqual(self.client.post(reverse('users:login'),{'username':user.username,'password':'Test!93Existing'}).url,reverse('courts:establecimientos'))
        self.client.logout()
        self.assertEqual(self.client.post(reverse('users:login'),{'username':user.username,'password':'Test!93Existing','next':'/novedades/'}).url,'/novedades/')

    def test_user_registration_keeps_default_and_does_not_accept_admin_role(self):
        response=self.client.post(reverse('users:register'),self.signup(is_staff='true',role='ADMIN'))
        self.assertEqual(response.url,reverse('courts:establecimientos'))
        user=get_user_model().objects.get(username='new_role_player')
        self.assertFalse(user.is_staff or user.is_superuser)

    def test_user_registration_keeps_public_next(self):
        self.assertEqual(self.client.post(reverse('users:register'),self.signup(next='/novedades/')).url,'/novedades/')
