"""Public information pages, navigation, auth pages, error pages and the label demo images."""

import io
from decimal import Decimal

from django.test import TestCase, override_settings
from PIL import Image

from blockchain.models import ChainConfig
from customauth.models import User
from labels.models import ScanRecord
from marketplace import services
from marketplace.models import Product

PASSWORD = 'S0me-Strong-Passw0rd!'


class InformationPagesTests(TestCase):
    def setUp(self):
        ChainConfig.objects.create(pk=1, mode='local')
        self.admin = User.objects.create_superuser(email='admin@example.com', password=PASSWORD, username='admin')
        self.potter = User.objects.create_user(
            email='potter@example.com', password=PASSWORD, username='potter', verified_email=True
        )
        self.product = Product.objects.create(
            unique_code='TC-TEST-7', name='Ash Vase', creator=self.potter, current_owner=self.potter,
            current_price=Decimal('5000'),
        )  # fmt: skip
        services.approve_product(self.product, self.admin)

    def test_new_pages_render_for_visitors(self):
        for url, text in [
            ('/features/', 'Everything a handmade piece'),
            ('/process/', 'From the kiln to a'),
            ('/technology/', 'invisible code'),
            ('/faq/', 'Questions &'),
            ('/verify-center/', 'What do you want to check?'),
        ]:
            r = self.client.get(url)
            self.assertEqual(r.status_code, 200, url)
            self.assertContains(r, text, msg_prefix=url)

    def test_navigation_links_to_new_pages(self):
        r = self.client.get('/')
        for url in ('/process/', '/features/', '/technology/', '/faq/', '/verify-center/'):
            self.assertContains(r, f'href="{url}"', msg_prefix=url)
        self.assertContains(r, 'Reveal hidden code')
        self.assertContains(r, 'Skip to content')

    def test_technology_shows_a_real_ledger_block(self):
        r = self.client.get('/technology/')
        self.assertContains(r, 'Real block from this ledger')
        self.assertContains(r, '"mint"')

    def test_verify_center_lookup(self):
        r = self.client.get('/verify-center/?code= tc-test-7 ')
        self.assertRedirects(r, '/trace/TC-TEST-7/', fetch_redirect_response=False)
        r = self.client.get('/verify-center/?code=NOPE-1', follow=True)
        self.assertContains(r, 'No approved piece has the code')

    def test_verify_center_hides_unapproved_pieces(self):
        Product.objects.create(unique_code='TC-HIDDEN', name='Draft', creator=self.potter, current_owner=self.potter,
                               current_price=Decimal('1'))  # fmt: skip
        r = self.client.get('/verify-center/?code=TC-HIDDEN', follow=True)
        self.assertContains(r, 'No approved piece has the code')

    def test_sample_label_variants(self):
        sizes = {}
        for q in ('original=1', '', 'reveal=1'):
            r = self.client.get('/sample-label.png?' + q)
            self.assertEqual(r['Content-Type'], 'image/png')
            img = Image.open(io.BytesIO(r.content)).convert('RGB')
            sizes[q] = img
        orig, enc, reveal = (sizes['original=1'], sizes[''], sizes['reveal=1'])
        self.assertEqual(orig.size, reveal.size)
        # the encoded label is visually close to the original; the reveal image is mostly mid-grey
        import numpy as np

        diff = np.abs(np.asarray(orig, float) - np.asarray(enc, float)).mean()
        self.assertLess(diff, 4)
        self.assertLess(abs(np.asarray(reveal, float).mean() - 128), 20)

    def test_product_page_has_link_preview_tags(self):
        r = self.client.get(self.product.get_absolute_url())
        self.assertContains(r, 'property="og:title"')
        self.assertContains(r, 'Ash Vase')


class AuthPagesTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email='mia@example.com', password=PASSWORD, username='mia', verified_email=True
        )

    def test_login_and_register_render(self):
        for url in ('/auth/login/', '/auth/register/', '/auth/forgot-password/'):
            r = self.client.get(url)
            self.assertEqual(r.status_code, 200, url)
            self.assertContains(r, 'autocomplete=', msg_prefix=url)

    def test_login_keeps_next(self):
        r = self.client.get('/auth/login/?next=/products/list/')
        self.assertContains(r, 'name="next" value="/products/list/"')
        r = self.client.post('/auth/login/', {'email': 'mia@example.com', 'password': PASSWORD,
                                              'next': '/products/list/'})  # fmt: skip
        self.assertRedirects(r, '/products/list/', fetch_redirect_response=False)

    def test_login_ignores_external_next(self):
        r = self.client.post('/auth/login/', {'email': 'mia@example.com', 'password': PASSWORD,
                                              'next': 'https://evil.example/'})  # fmt: skip
        self.assertRedirects(r, '/', fetch_redirect_response=False)

    def test_register_shows_field_errors(self):
        r = self.client.post('/auth/register/', {'name': 'X', 'username': 'mia', 'email': 'mia@example.com',
                                                 'password': 'short', 'confirm_password': 'other'})  # fmt: skip
        self.assertContains(r, 'Username already taken.')
        self.assertContains(r, 'An account with this email already exists.')
        self.assertContains(r, 'has-error')

    def test_long_passwords_are_accepted(self):
        long_pw = 'correct-horse-battery-staple-' * 3
        r = self.client.post('/auth/register/', {'name': 'Lee', 'username': 'lee', 'email': 'lee@example.com',
                                                 'password': long_pw, 'confirm_password': long_pw})  # fmt: skip
        self.assertEqual(r.status_code, 302)
        self.assertTrue(User.objects.get(email='lee@example.com').check_password(long_pw))


class ErrorPagesTests(TestCase):
    @override_settings(DEBUG=False)
    def test_custom_404(self):
        r = self.client.get('/no-such-page/')
        self.assertEqual(r.status_code, 404)
        self.assertContains(r, 'slipped off the wheel', status_code=404)

    def test_500_template_renders_without_context(self):
        from django.template.loader import render_to_string

        html = render_to_string('500.html')
        self.assertIn('Something cracked in the kiln', html)


class ScanResultRegressionTests(TestCase):
    def test_failed_scan_with_photo_count_renders(self):
        """Older failed scans stored details={'photos': <int>}; the result page used to crash with a 500."""
        scan = ScanRecord.objects.create(result='unreadable', source='web', details={'photos': 1, 'elapsed_ms': 10})
        r = self.client.get(scan.get_absolute_url())
        self.assertEqual(r.status_code, 200)


class CreateDatabaseCommandTests(TestCase):
    def test_sqlite_needs_nothing(self):
        from io import StringIO

        from django.core.management import call_command

        out = StringIO()
        call_command('create_database', stdout=out)
        self.assertIn('nothing to create', out.getvalue())
