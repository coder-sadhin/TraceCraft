import io
from decimal import Decimal

import numpy as np
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase, override_settings
from PIL import Image

from blockchain.models import ChainConfig
from customauth.models import User
from labels import services
from labels.models import ScanRecord, SecurityLabel, luhn_valid
from labels.watermark import codec, decode, embed, metrics, simulate
from marketplace import services as market
from marketplace.models import Product

KEY = 'unit-test-key'
LOGO = np.asarray(Image.open(services.MASTER_LOGO).convert('RGB'))


def jpeg_upload(rgb, name='photo.jpg'):
    buf = io.BytesIO()
    Image.fromarray(rgb).save(buf, format='JPEG', quality=90)
    return SimpleUploadedFile(name, buf.getvalue(), 'image/jpeg')


class CodecTests(SimpleTestCase):
    def test_roundtrip_and_error_correction(self):
        bits = codec.encode_payload('482915736201', KEY)
        soft = (bits.astype(float) * 2 - 1) * 3
        soft[[0, 9, 18, 40, 77]] *= -1  # flip 5 bits in different bytes
        result = codec.decode_payload(soft, KEY)
        self.assertTrue(result.ok)
        self.assertEqual(result.code, '482915736201')

    def test_wrong_key_does_not_decode(self):
        bits = codec.encode_payload('482915736201', KEY)
        self.assertFalse(codec.decode_payload(bits.astype(float) * 2 - 1, 'other-key').ok)

    def test_zero_code_is_reserved(self):
        with self.assertRaises(ValueError):
            codec.encode_payload('000000000000', KEY)


class WatermarkTests(SimpleTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.encoded = embed.encode(LOGO, '482915736201', KEY)

    def test_size_and_invisibility(self):
        self.assertEqual(self.encoded.shape, (512, 512, 3))  # < 590 px -> 4.33 cm at 300 DPI
        q = metrics.report(LOGO, self.encoded)
        self.assertGreater(q['psnr'], 38)
        self.assertGreater(q['ssim'], 0.98)

    def test_digital_encoded_decodes(self):
        r = decode.decode_image(self.encoded, LOGO, KEY)
        self.assertEqual((r.status, r.code), ('ok', '482915736201'))

    def test_original_returns_all_zeros(self):
        r = decode.decode_image(LOGO, LOGO, KEY)
        self.assertEqual((r.status, r.code), ('not_encoded', '000000000000'))

    def test_print_and_photo_simulation(self):
        for seed in range(3):
            photo = simulate.print_and_photograph(self.encoded, seed=seed)
            r = decode.decode_image(photo, LOGO, KEY)
            self.assertEqual((r.status, r.code), ('ok', '482915736201'), f'seed {seed}: {r.message}')

    def test_photographed_original_returns_zeros(self):
        r = decode.decode_image(simulate.print_and_photograph(LOGO, seed=7), LOGO, KEY)
        self.assertEqual(r.code, '000000000000')

    def test_rotated_photo(self):
        rotated = np.rot90(simulate.print_and_photograph(self.encoded, seed=11)).copy()
        r = decode.decode_image(rotated, LOGO, KEY)
        self.assertEqual(r.code, '482915736201')

    def test_unrecognisable_image_is_error(self):
        noise = (np.random.default_rng(0).random((800, 800, 3)) * 255).astype(np.uint8)
        r = decode.decode_image(noise, LOGO, KEY)
        self.assertEqual(r.status, 'error')
        self.assertIsNone(r.code)


@override_settings(LABEL_SECRET=KEY)
class LabelFlowTests(TestCase):
    def setUp(self):
        ChainConfig.objects.create(pk=1, mode='local')
        self.admin = User.objects.create_superuser(email='admin@example.com', password='x', username='admin')
        self.potter = User.objects.create_user(
            email='p@example.com', password='x', username='potter', verified_email=True
        )
        self.product = Product.objects.create(
            unique_code='TC-T-1',
            name='Tea Bowl',
            creator=self.potter,
            current_owner=self.potter,
            current_price=Decimal('100'),
        )
        market.approve_product(self.product, self.admin)
        self.label = services.issue_label(self.product, self.potter)

    def encoded_rgb(self):
        with self.label.encoded_image.open('rb') as fh:
            return np.asarray(Image.open(fh).convert('RGB'))

    def test_issue_label(self):
        self.assertTrue(luhn_valid(self.label.code))
        self.assertTrue(self.label.anchor_tx)
        self.assertGreater(self.label.quality['psnr'], 38)
        with self.assertRaises(ValueError):
            services.issue_label(self.product, self.potter)  # one active label per item

    def test_verify_genuine(self):
        photo = simulate.print_and_photograph(self.encoded_rgb(), seed=3)
        r = self.client.post('/verify/', {'photo': jpeg_upload(photo)})
        scan = ScanRecord.objects.get()
        self.assertRedirects(r, scan.get_absolute_url())
        self.assertEqual(scan.result, ScanRecord.RESULT_GENUINE)
        self.assertEqual(scan.label, self.label)
        self.assertContains(self.client.get(scan.get_absolute_url()), 'Genuine TraceCraft piece')

    def test_verify_unencoded_logo(self):
        photo = simulate.print_and_photograph(LOGO, seed=4)
        self.client.post('/verify/', {'photo': jpeg_upload(photo)})
        scan = ScanRecord.objects.get()
        self.assertEqual(scan.result, ScanRecord.RESULT_NOT_GENUINE)
        self.assertEqual(scan.decoded_code, '000000000000')

    def test_revoked_label_is_suspicious(self):
        services.revoke_label(self.label, 'lost')
        photo = simulate.print_and_photograph(self.encoded_rgb(), seed=5)
        self.client.post('/verify/', {'photo': jpeg_upload(photo)})
        self.assertEqual(ScanRecord.objects.get().result, ScanRecord.RESULT_SUSPICIOUS)

    def test_api_decode_and_verify(self):
        r = self.client.post('/api/labels/decode/', {'image': jpeg_upload(self.encoded_rgb())})
        self.assertEqual(r.json()['code'], self.label.code)
        r = self.client.post('/api/labels/verify/', {'image': jpeg_upload(LOGO)})
        self.assertEqual(r.json()['result'], 'not_genuine')

    def test_print_sheet_pdf(self):
        self.client.force_login(self.potter)
        r = self.client.get(f'/labels/{self.label.pk}/sheet.pdf')
        self.assertEqual(r['Content-Type'], 'application/pdf')
        self.label.refresh_from_db()
        self.assertEqual(self.label.status, SecurityLabel.STATUS_PRINTED)
