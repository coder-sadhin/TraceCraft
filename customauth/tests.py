from django.core import mail
from django.test import TestCase
from django.urls import reverse

from customauth.models import User

PASSWORD = 'S0me-Strong-Passw0rd!'


class LoginTests(TestCase):
    def test_unverified_user_gets_confirm_email_link_not_reset_link(self):
        User.objects.create_user(email='a@example.com', password=PASSWORD)
        self.client.post(reverse('customauth:login'), {'email': 'a@example.com', 'password': PASSWORD})
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn('/auth/confirm/', mail.outbox[0].body)
        self.assertNotIn('/auth/reset-password/', mail.outbox[0].body)

    def test_unverified_active_user_can_confirm_email(self):
        user = User.objects.create_user(email='a@example.com', password=PASSWORD, email_token='tok')
        self.client.get(reverse('customauth:confirm_email', args=['tok']))
        user.refresh_from_db()
        self.assertTrue(user.verified_email)

    def test_next_rejects_external_redirect(self):
        User.objects.create_user(email='a@example.com', password=PASSWORD, verified_email=True)
        r = self.client.post(
            reverse('customauth:login') + '?next=https://evil.example.com/',
            {'email': 'a@example.com', 'password': PASSWORD},
        )
        self.assertRedirects(r, reverse('main:index'), fetch_redirect_response=False)

    def test_next_allows_local_redirect(self):
        User.objects.create_user(email='a@example.com', password=PASSWORD, verified_email=True)
        r = self.client.post(
            reverse('customauth:login') + '?next=/auth/profile/',
            {'email': 'a@example.com', 'password': PASSWORD},
        )
        self.assertRedirects(r, '/auth/profile/', fetch_redirect_response=False)

    def test_login_email_is_case_insensitive(self):
        User.objects.create_user(email='a@example.com', password=PASSWORD, verified_email=True)
        r = self.client.post(reverse('customauth:login'), {'email': 'A@Example.com', 'password': PASSWORD})
        self.assertRedirects(r, reverse('main:index'), fetch_redirect_response=False)


class RegisterTests(TestCase):
    def _data(self, **kw):
        data = {
            'name': 'Alice',
            'username': 'alice',
            'email': 'a@example.com',
            'password': PASSWORD,
            'confirm_password': PASSWORD,
        }
        data.update(kw)
        return data

    def test_register_and_confirm(self):
        r = self.client.post(reverse('customauth:register'), self._data())
        self.assertRedirects(r, reverse('customauth:login'), fetch_redirect_response=False)
        user = User.objects.get(email='a@example.com')
        self.assertEqual(user.profile.name, 'Alice')
        r = self.client.get(reverse('customauth:confirm_email', args=[user.email_token]))
        user.refresh_from_db()
        self.assertTrue(user.is_active and user.verified_email)

    def test_duplicate_email_does_not_crash(self):
        User.objects.create_user(email='a@example.com', password=PASSWORD)
        r = self.client.post(reverse('customauth:register'), self._data(email='A@example.com'))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(User.objects.count(), 1)

    def test_invalid_email_rejected(self):
        r = self.client.post(reverse('customauth:register'), self._data(email='not-an-email'))
        self.assertEqual(r.status_code, 200)
        self.assertFalse(User.objects.exists())


class ForgotPasswordTests(TestCase):
    def test_reset_link_uses_request_scheme_and_flow_works(self):
        User.objects.create_user(email='a@example.com', password=PASSWORD, verified_email=True)
        self.client.post(reverse('customauth:forgot_password'), {'email': 'a@example.com'})
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn('http://testserver/auth/reset-password/', mail.outbox[0].body)
        token = User.objects.get().password_reset_token
        new = 'An0ther-Strong-Pass!'
        r = self.client.post(
            reverse('customauth:set_password', args=[token]), {'password': new, 'confirm_password': new}
        )
        self.assertRedirects(r, reverse('customauth:login'), fetch_redirect_response=False)
        self.assertTrue(User.objects.get().check_password(new))

    def test_unknown_email_does_not_reveal_account_existence(self):
        User.objects.create_user(email='a@example.com', password=PASSWORD)
        r1 = self.client.post(reverse('customauth:forgot_password'), {'email': 'a@example.com'}, follow=True)
        r2 = self.client.post(reverse('customauth:forgot_password'), {'email': 'nobody@example.com'}, follow=True)
        self.assertEqual([str(m) for m in r1.context['messages']], [str(m) for m in r2.context['messages']])


class PackageExportsTests(TestCase):
    def test_star_imports_work(self):
        exec('from customauth.models import *', {})
        exec('from customauth.views import *', {})
        exec('from dashboard.views import *', {})
