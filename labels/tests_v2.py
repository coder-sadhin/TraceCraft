"""Signed payload v2, print gate, print PDFs, signed API v1, receipts, rate limits and permissions."""

import io
import time
import uuid
from unittest import mock
from datetime import date
from decimal import Decimal

import numpy as np
from django.core.cache import cache
from django.core.files.base import ContentFile
from django.test import SimpleTestCase, TestCase, override_settings
from PIL import Image

from blockchain.models import ChainConfig
from customauth.models import User
from labels import api_auth, services
from labels.models import ApiClient, LabelDesign, ScanRecord
from labels.tests import KEY, LOGO, jpeg_upload
from labels.watermark import codec, decode, embed, simulate
from marketplace import services as market
from marketplace.models import Product, ProductImage


class PayloadV2Tests(SimpleTestCase):
    def test_v2_roundtrip_carries_binding_and_day(self):
        bits = codec.encode_payload('482915736201', KEY, product_code='TC-A-1', issue_day=date(2026, 12, 15))
        self.assertEqual(bits.size, codec.total_bits(2))
        soft = (bits.astype(float) * 2 - 1) * 3
        soft[[0, 17, 40, 130]] *= -1  # 4 damaged bytes: the most Reed-Solomon (8 parity bytes) repairs
        r = codec.decode_payload(soft, KEY)
        self.assertTrue(r.ok)
        self.assertEqual((r.code, r.version), ('482915736201', 2))
        self.assertEqual(r.product_hash, codec.hash_product('TC-A-1'))
        self.assertEqual(r.issue_date, date(2026, 12, 15))

    def test_erasure_search_continues_after_rs_candidate_with_bad_hmac(self):
        # Reproduction: six damaged bytes; the first RS-valid candidate at k=2 has
        # a bad HMAC, while the candidate at k=4 is the authentic payload.
        bits = codec.encode_payload('482915736201', KEY, product_code='TC-A-1', issue_day=date(2026, 12, 15))
        soft = (bits.astype(float) * 2 - 1) * 3
        for byte in [0, 2, 4, 10, 13, 17]:
            soft[byte * 8 : (byte + 1) * 8] *= -1
            soft[byte * 8 : (byte + 1) * 8] = np.where(soft[byte * 8 : (byte + 1) * 8] > 0, 0.1, -0.1)
        result = codec.decode_payload(soft, KEY)
        self.assertTrue(result.ok, result.reason)
        self.assertEqual(result.code, '482915736201')
        self.assertEqual(result.erasures, 4)

    def test_v2_rejects_other_key(self):
        bits = codec.encode_payload('482915736201', KEY, product_code='TC-A-1')
        self.assertFalse(codec.decode_payload(bits.astype(float) * 2 - 1, 'another-key').ok)

    def test_legacy_v1_still_decodes(self):
        bits = codec.encode_payload('482915736201', KEY, version=1)
        self.assertEqual(bits.size, codec.total_bits(1))
        r = codec.decode_payload(bits.astype(float) * 2 - 1, KEY)
        self.assertEqual((r.ok, r.code, r.version), (True, '482915736201', 1))

    def test_unexpected_length_is_an_error(self):
        with self.assertRaises(ValueError):
            codec.decode_payload(np.ones(100), KEY)

    def test_v2_label_survives_print_and_photo(self):
        encoded = embed.encode(LOGO, '482915736201', KEY, product_code='TC-A-1')
        photo = simulate.print_and_photograph(encoded, seed=11)
        r = decode.decode_images([photo], {'d': LOGO}, KEY)
        self.assertEqual((r.status, r.code), ('ok', '482915736201'))
        self.assertEqual(r.details['payload_version'], 2)
        self.assertGreater(r.details['damage']['intact_pct'], 50)
        self.assertIsNotNone(r.overlay_rgb)


class LabelV2FlowTests(TestCase):
    def setUp(self):
        ChainConfig.objects.create(pk=1, mode='local')
        self.admin = User.objects.create_superuser(email='admin@example.com', password='x', username='admin')
        self.potter = User.objects.create_user(email='p@example.com', password='x', username='potter',
                                               verified_email=True)  # fmt: skip
        self.other = User.objects.create_user(email='o@example.com', password='x', username='other',
                                              verified_email=True)  # fmt: skip
        self.product = Product.objects.create(unique_code='TC-V2-1', name='Bowl', creator=self.potter,
                                              current_owner=self.potter, current_price=Decimal('100'))  # fmt: skip
        market.approve_product(self.product, self.admin)
        self.label = services.issue_label(self.product, self.potter)

    def photo(self, seed=3):
        with self.label.encoded_image.open('rb') as fh:
            return simulate.print_and_photograph(np.asarray(Image.open(fh).convert('RGB')), seed=seed)

    def test_new_labels_use_signed_payload(self):
        self.assertEqual(self.label.payload['version'], 2)
        self.assertEqual(self.label.payload['product_hash'], codec.hash_product('TC-V2-1').hex())

    def test_scan_stores_damage_map_and_binding(self):
        self.client.post('/verify/', {'photo': jpeg_upload(self.photo())})
        scan = ScanRecord.objects.get()
        self.assertEqual(scan.result, ScanRecord.RESULT_GENUINE)
        self.assertTrue(scan.overlay)
        self.assertGreater(scan.cell_integrity, 50)
        page = self.client.get(scan.get_absolute_url())
        self.assertContains(page, 'Print-damage map')
        self.assertContains(page, 'matches this item')

    def test_print_gate_blocks_weak_logo(self):
        weak = LabelDesign.objects.create(name='Weak', image=self.label.design.image.name, analysis={'score': 30})
        other = Product.objects.create(unique_code='TC-V2-2', name='Cup', creator=self.potter,
                                       current_owner=self.potter, current_price=Decimal('10'))  # fmt: skip
        market.approve_product(other, self.admin)
        with self.assertRaises(ValueError):
            services.issue_label(other, self.potter, design=weak)
        weak.analysis = {'score': 30, 'gate_override': True}
        weak.save()
        self.assertTrue(services.issue_label(other, self.potter, design=weak).pk)

    def test_print_pdfs(self):
        self.client.force_login(self.potter)
        pk = self.label.pk
        for url in (f'/labels/{pk}/sheet.pdf?copies=15&lot=LOT%201', f'/labels/{pk}/print-test.pdf',
                    '/labels/batch.pdf?codes=TC-V2-1&copies=2&lot=B'):  # fmt: skip
            r = self.client.get(url)
            self.assertEqual(r.status_code, 200, url)
            self.assertEqual(b''.join(r.streaming_content)[:4], b'%PDF', url)

    def test_other_users_cannot_print_or_see_the_design(self):
        self.client.force_login(self.other)
        self.assertNotEqual(self.client.get(f'/labels/{self.label.pk}/print-test.pdf').status_code, 200)
        r = self.client.get('/labels/batch.pdf?codes=TC-V2-1', follow=True)
        self.assertContains(r, 'Select at least one item')
        self.assertEqual(self.client.get(f'/labels/design/{self.label.design_id}/original.png').status_code, 404)


@override_settings(LABEL_PUBLIC_RATE_LIMIT=2, LABEL_API_RATE_LIMIT=2)
class RateLimitTests(TestCase):
    def setUp(self):
        cache.clear()

    @mock.patch('labels.ratelimit.time.time', return_value=60_000.0)  # one fixed minute window
    def test_public_api_is_throttled(self, _clock):
        junk = jpeg_upload(np.full((300, 300, 3), 128, np.uint8))
        codes = []
        for _ in range(3):
            junk.seek(0)
            codes.append(self.client.post('/api/labels/decode/', {'image': junk}).status_code)
        self.assertEqual(codes[-1], 429, codes)


class SignedApiTests(TestCase):
    def setUp(self):
        cache.clear()
        ChainConfig.objects.create(pk=1, mode='local')
        self.client_app = ApiClient.generate('Partner shop', rate_limit=5)

    def headers(self, nonce=None, secret=None, ts=None):
        ts = str(ts or int(time.time()))
        nonce = nonce or uuid.uuid4().hex
        sig = api_auth.sign_request(secret or self.client_app.secret, self.client_app.key_id, ts, nonce)
        return {'HTTP_X_API_KEY': self.client_app.key_id, 'HTTP_X_API_TIMESTAMP': ts, 'HTTP_X_API_NONCE': nonce,
                'HTTP_X_API_SIGNATURE': sig}  # fmt: skip

    def decode(self, **h):
        img = jpeg_upload(np.full((300, 300, 3), 128, np.uint8))
        return self.client.post('/api/v1/decode/', {'image': img}, **h)

    def test_signed_request_and_receipt(self):
        r = self.decode(**self.headers())
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r['X-RateLimit-Limit'], '5')
        receipt = r.json()['receipt']
        ok = self.client.post('/api/v1/receipts/verify/', {'receipt': receipt}).json()
        self.assertTrue(ok['valid'])
        tampered = receipt[:-3] + ('AAA' if not receipt.endswith('AAA') else 'BBB')
        self.assertEqual(self.client.post('/api/v1/receipts/verify/', {'receipt': tampered}).status_code, 400)

    def test_rejections(self):
        self.assertEqual(self.decode().status_code, 401)  # no credentials
        self.assertEqual(self.decode(**self.headers(secret='wrong')).status_code, 401)
        self.assertEqual(self.decode(**self.headers(ts=int(time.time()) - 3600)).status_code, 401)
        h = self.headers(nonce='same-nonce-123')
        self.assertEqual(self.decode(**h).status_code, 200)
        self.assertEqual(self.decode(**h).json()['error_code'], 'REPLAYED_REQUEST')

    def test_info_is_public(self):
        self.assertEqual(self.client.get('/api/v1/').json()['version'], 'v1')


class PanelSafetyTests(SimpleTestCase):
    def test_csv_formula_injection_is_neutralised(self):
        from panel.views import _csv_cell

        self.assertEqual(_csv_cell('=HYPERLINK("x")'), '\'=HYPERLINK("x")')
        self.assertEqual(_csv_cell('Hana Kim'), 'Hana Kim')
        self.assertEqual(_csv_cell(12), 12)


class ImageIoTests(SimpleTestCase):
    def test_png_bytes_roundtrip(self):
        rgb = np.zeros((8, 8, 3), np.uint8)
        self.assertEqual(np.asarray(Image.open(io.BytesIO(services.png_bytes(rgb)))).shape, (8, 8, 3))


class ClientIpTests(SimpleTestCase):
    def test_forwarded_header_is_ignored_without_a_proxy(self):
        from django.test import RequestFactory

        from marketplace.activity import client_ip

        req = RequestFactory().get('/', HTTP_X_FORWARDED_FOR='1.2.3.4', REMOTE_ADDR='10.0.0.9')
        self.assertEqual(client_ip(req), '10.0.0.9')
        with override_settings(TRUST_X_FORWARDED_FOR=True):
            self.assertEqual(client_ip(req), '1.2.3.4')


class PrivateMediaTests(TestCase):
    """Encoded labels, personal photo copies and receipts are only served to the right people."""

    def setUp(self):
        ChainConfig.objects.create(pk=1, mode='local')
        self.admin = User.objects.create_superuser(email='admin@example.com', password='x', username='admin')
        mk = lambda n: User.objects.create_user(  # noqa: E731
            email=f'{n}@example.com', password='x', username=n, verified_email=True
        )
        self.potter, self.buyer, self.stranger = mk('potter'), mk('buyer'), mk('stranger')
        self.product = Product.objects.create(unique_code='TC-PM-1', name='Jar', creator=self.potter,
                                              current_owner=self.potter, current_price=Decimal('100'))  # fmt: skip
        market.approve_product(self.product, self.admin)
        self.label = services.issue_label(self.product, self.potter)

    def status(self, user, url):
        self.client.logout()
        if user:
            self.client.force_login(user)
        return self.client.get(url).status_code

    def test_encoded_label_image(self):
        url = f'/labels/{self.label.pk}/image.png'
        self.assertEqual(self.status(None, url), 302)  # login first
        self.assertEqual(self.status(self.stranger, url), 404)
        self.assertEqual(self.status(self.potter, url), 200)
        self.assertEqual(self.status(self.admin, url), 200)
        self.label.refresh_from_db()
        self.assertNotEqual(self.label.status, 'printed')  # a preview is not a print

    def test_receipt(self):
        from marketplace.models import OwnershipTransfer

        t = market.start_checkout(self.product, self.buyer)
        t.payment_receipt.save('r.png', ContentFile(services.png_bytes(np.zeros((8, 8, 3), np.uint8))))
        url = f'/orders/receipt/{t.pk}/'
        self.assertEqual(self.status(self.stranger, url), 404)
        self.assertEqual(self.status(self.buyer, url), 200)
        self.assertEqual(self.status(self.potter, url), 200)
        self.assertEqual(self.status(self.admin, url), 200)
        self.assertTrue(OwnershipTransfer.objects.filter(pk=t.pk).exists())

    def test_personal_photo_copy(self):
        from labels.models import ImageCertificate

        cert = ImageCertificate.objects.create(code='981234567890', kind=ImageCertificate.KIND_DOWNLOAD,
                                               product=self.product, product_code='TC-PM-1', product_name='Jar',
                                               reference_name='x', downloaded_by=self.buyer)  # fmt: skip
        cert.encoded_file.save('c.png', ContentFile(services.png_bytes(np.zeros((8, 8, 3), np.uint8))))
        url = f'/certificates/{cert.code}/image/'
        self.assertEqual(self.status(None, url), 404)
        self.assertEqual(self.status(self.stranger, url), 404)
        self.assertEqual(self.status(self.buyer, url), 200)
        self.assertEqual(self.status(self.potter, url), 200)


class MediaVisibilityTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser(email='admin@example.com', password='x', username='admin')
        mk = lambda n: User.objects.create_user(  # noqa: E731
            email=f'{n}@example.com', password='x', username=n, verified_email=True
        )
        self.potter, self.buyer, self.stranger = mk('potter'), mk('buyer'), mk('stranger')
        self.product = Product.objects.create(unique_code='TC-MEDIA-1', name='Vase', creator=self.potter,
                                              current_owner=self.potter, current_price=Decimal('100'))  # fmt: skip
        self.image = ProductImage.objects.create(product=self.product)
        self.image.image.save('original.png', ContentFile(services.png_bytes(np.zeros((8, 8, 3), np.uint8))))

    def test_trace_uses_the_same_visibility_policy_as_product_detail(self):
        url = self.product.get_trace_url()
        self.assertRedirects(self.client.get(url), '/products/browse/', fetch_redirect_response=False)
        self.client.force_login(self.potter)
        self.assertEqual(self.client.get(url).status_code, 200)
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(url).status_code, 200)
        Product.objects.filter(pk=self.product.pk).update(is_approved=True)
        self.client.logout()
        self.assertEqual(self.client.get(url).status_code, 200)

    def test_original_photo_requires_a_privileged_product_role(self):
        url = f'/products/{self.product.unique_code}/photos/{self.image.pk}/original/'
        self.assertEqual(self.client.get(url).status_code, 302)
        self.client.force_login(self.stranger)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.client.force_login(self.potter)
        self.assertEqual(self.client.get(url).status_code, 200)
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(url).status_code, 200)
        self.client.logout()
        self.assertEqual(self.client.get(f'/media/{self.image.image.name}').status_code, 404)

    def test_display_fallback_is_visible_only_when_the_product_is_visible(self):
        url = f'/products/{self.product.unique_code}/photos/{self.image.pk}/image/'
        self.assertEqual(self.client.get(url).status_code, 404)
        self.client.force_login(self.potter)
        self.assertEqual(self.client.get(url).status_code, 200)
        Product.objects.filter(pk=self.product.pk).update(is_approved=True)
        self.client.logout()
        self.assertEqual(self.client.get(url).status_code, 200)

    def test_payment_qr_is_private_and_available_to_order_participants(self):
        self.admin.profile.payment_qr.save(
            'pay.png', ContentFile(services.png_bytes(np.zeros((8, 8, 3), np.uint8)))
        )
        url = f'/auth/payment-qr/{self.admin.pk}/'
        self.assertEqual(self.client.get(url).status_code, 302)
        self.client.force_login(self.stranger)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(url).status_code, 200)
        from marketplace.models import OwnershipTransfer

        OwnershipTransfer.objects.create(
            product=self.product, from_user=self.potter, to_user=self.buyer, sale_price=Decimal('100')
        )
        self.client.force_login(self.buyer)
        # An order with somebody else must not expose this admin's payment address.
        self.assertEqual(self.client.get(url).status_code, 404)
        OwnershipTransfer.objects.create(
            product=self.product, from_user=self.admin, to_user=self.buyer, sale_price=Decimal('50')
        )
        self.assertEqual(self.client.get(url).status_code, 200)
        self.assertEqual(self.client.get(f'/media/{self.admin.profile.payment_qr.name}').status_code, 404)
