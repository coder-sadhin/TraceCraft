from unittest import mock

from django.core import mail
from django.core.mail import EmailMessage
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from datetime import timedelta

from customauth.models import LoginThrottle, User
from customauth.security import MAX_LOGIN_FAILURES
from marketplace.models import PlatformSettings


def set_verification(value):
    platform = PlatformSettings.load()
    platform.require_email_verification = value
    platform.save(update_fields=['require_email_verification'])

PASSWORD = 'S0me-Strong-Passw0rd!'


class LoginTests(TestCase):
    def test_unverified_user_gets_confirm_email_link_not_reset_link(self):
        set_verification(True)
        User.objects.create_user(email='a@example.com', password=PASSWORD)
        self.client.post(reverse('customauth:login'), {'email': 'a@example.com', 'password': PASSWORD})
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn('/auth/confirm/', mail.outbox[0].body)
        self.assertNotIn('/auth/reset-password/', mail.outbox[0].body)

    def test_unverified_active_user_can_confirm_email(self):
        user = User.objects.create_user(
            email='a@example.com', password=PASSWORD, email_token='tok', email_token_created_at=timezone.now()
        )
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
        set_verification(True)
        r = self.client.post(reverse('customauth:register'), self._data())
        self.assertRedirects(r, reverse('customauth:login'), fetch_redirect_response=False)
        user = User.objects.get(email='a@example.com')
        self.assertEqual(user.profile.name, 'Alice')
        r = self.client.get(reverse('customauth:confirm_email', args=[user.email_token]))
        user.refresh_from_db()
        self.assertTrue(user.is_active and user.verified_email)

    def test_mail_failure_does_not_500_or_leave_an_account(self):
        set_verification(True)
        with mock.patch.object(EmailMessage, 'send', side_effect=OSError('smtp down')):
            r = self.client.post(reverse('customauth:register'), self._data(email='down@example.com'))
        self.assertEqual(r.status_code, 200)
        self.assertIn('could not send', r.content.decode().lower())
        self.assertFalse(User.objects.filter(email='down@example.com').exists())

    def test_register_without_verification_creates_a_usable_account(self):
        r = self.client.post(reverse('customauth:register'), self._data())
        self.assertRedirects(r, reverse('customauth:login'), fetch_redirect_response=False)
        user = User.objects.get(email='a@example.com')
        self.assertTrue(user.is_active and user.verified_email)
        self.assertEqual(user.email_token, '')
        self.assertEqual(len(mail.outbox), 0)
        r = self.client.post(reverse('customauth:login'), {'email': 'a@example.com', 'password': PASSWORD})
        self.assertEqual(r.status_code, 302)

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


class AccountSecurityTests(TestCase):
    def pending_user(self, **state):
        values = {
            'is_active': False,
            'email_token': 'confirmation-token',
            'email_token_created_at': timezone.now(),
        }
        values.update(state)
        return User.objects.create_user(
            email='pending@example.com', password=PASSWORD, username='pending', **values
        )

    def test_suspension_ends_an_existing_authenticated_session(self):
        user = User.objects.create_user(email='a@example.com', password=PASSWORD, verified_email=True)
        self.client.force_login(user)
        user.suspended_until = timezone.now() + timedelta(days=7)
        user.save(update_fields=['suspended_until'])
        response = self.client.get('/dashboard/')
        self.assertRedirects(response, reverse('customauth:login'), fetch_redirect_response=False)
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_confirmation_does_not_activate_admin_disabled_account(self):
        user = self.pending_user(disabled_by_admin=True)
        self.client.get(reverse('customauth:confirm_email', args=[user.email_token]))
        user.refresh_from_db()
        self.assertFalse(user.is_active or user.verified_email)
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_confirmation_does_not_activate_suspended_account(self):
        user = self.pending_user(suspended_until=timezone.now() + timedelta(days=7))
        self.client.get(reverse('customauth:confirm_email', args=[user.email_token]))
        user.refresh_from_db()
        self.assertFalse(user.is_active or user.verified_email)
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_expired_confirmation_token_is_rejected_and_cleared(self):
        user = self.pending_user(email_token_created_at=timezone.now() - timedelta(hours=25))
        self.client.get(reverse('customauth:confirm_email', args=[user.email_token]))
        user.refresh_from_db()
        self.assertFalse(user.is_active or user.verified_email)
        self.assertIsNone(user.email_token)
        self.assertIsNone(user.email_token_created_at)

    def test_admin_verification_preserves_administrative_disable(self):
        admin = User.objects.create_superuser(email='admin@example.com', password=PASSWORD, username='admin')
        user = self.pending_user(disabled_by_admin=True)
        self.client.force_login(admin)
        self.client.post(f'/admin/users/{user.pk}/verify/')
        user.refresh_from_db()
        self.assertTrue(user.verified_email)
        self.assertFalse(user.is_active)
        self.assertTrue(user.disabled_by_admin)

    def test_repeated_failures_lock_the_login_and_block_valid_password(self):
        User.objects.create_user(email='a@example.com', password=PASSWORD, verified_email=True)
        url = reverse('customauth:login')
        for _ in range(MAX_LOGIN_FAILURES):
            self.client.post(url, {'email': 'a@example.com', 'password': 'wrong-password'})
        self.assertEqual(LoginThrottle.objects.get().failures, MAX_LOGIN_FAILURES)
        self.client.post(url, {'email': 'a@example.com', 'password': PASSWORD})
        self.assertNotIn('_auth_user_id', self.client.session)
        self.assertIsNotNone(LoginThrottle.objects.get().locked_until)
