import io
from decimal import Decimal
from unittest import mock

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

    def test_scan_result_survives_an_unwritable_media_folder(self):
        photo = simulate.print_and_photograph(self.encoded_rgb(), seed=6)
        with mock.patch('django.core.files.storage.filesystem.FileSystemStorage._save',
                        side_effect=PermissionError(13, 'Permission denied')):
            r = self.client.post('/verify/', {'photo': jpeg_upload(photo)}, follow=True)
        scan = ScanRecord.objects.get()
        self.assertEqual(scan.result, ScanRecord.RESULT_GENUINE)
        self.assertFalse(scan.image)
        self.assertContains(r, 'Genuine TraceCraft piece')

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


class ErrorCodeAndMultiPhotoTests(SimpleTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.encoded = embed.encode(LOGO, '271828182845', KEY)

    def test_error_codes(self):
        tiny = (np.random.default_rng(1).random((120, 120, 3)) * 255).astype(np.uint8)
        self.assertEqual(decode.decode_image(tiny, LOGO, KEY).error_code, 'IMAGE_TOO_SMALL')
        noise = (np.random.default_rng(2).random((900, 900, 3)) * 255).astype(np.uint8)
        self.assertEqual(decode.decode_image(noise, LOGO, KEY).error_code, 'LOGO_NOT_FOUND')
        dark = (simulate.print_and_photograph(self.encoded, seed=8, light=0.12)).astype(np.uint8)
        r = decode.decode_image(dark, LOGO, KEY)
        self.assertIn(r.status, ('error', 'ok'))  # either too dark, or still readable — never a wrong code
        if r.status == 'ok':
            self.assertEqual(r.code, '271828182845')

    def test_multi_photo_combination(self):
        photos = [simulate.print_and_photograph(self.encoded, seed=20 + i, blur=2.2) for i in range(3)]
        r = decode.decode_images(photos, {'logo': LOGO}, KEY)
        self.assertEqual((r.status, r.code, r.photos_used), ('ok', '271828182845', 3))

    def test_detects_the_right_design(self):
        other = np.ascontiguousarray(np.rot90(LOGO))  # a different "logo"
        r = decode.decode_images([self.encoded], {'a': other, 'b': LOGO}, KEY)
        self.assertEqual((r.design_id, r.code), ('b', '271828182845'))


class DesignToolTests(SimpleTestCase):
    def test_prepare_transparent_non_square_logo(self):
        from labels.design import analyze

        img = Image.new('RGBA', (900, 300), (0, 0, 0, 0))
        img.paste(Image.fromarray(LOGO).resize((300, 300)), (300, 0))
        rgb = analyze.prepare_logo_image(img)
        self.assertEqual(rgb.shape, (512, 512, 3))
        result = analyze.analyse(rgb)
        self.assertIn(result['verdict'], ('excellent', 'good', 'poor'))

    def test_master_logo_scores_well_and_self_tests(self):
        from labels.design import analyze

        self.assertNotEqual(analyze.analyse(LOGO)['verdict'], 'poor')
        st = analyze.self_test(LOGO, KEY, 5.0, trials=2)
        self.assertEqual(st['decoded'], 2)
        self.assertTrue(st['unencoded_zero'])


class CalibrationAndEvaluationTests(SimpleTestCase):
    def test_calibration_codes(self):
        from labels.models import CALIBRATION_STRENGTHS, calibration_code, calibration_strength

        codes = {calibration_code(s) for s in CALIBRATION_STRENGTHS}
        self.assertEqual(len(codes), len(CALIBRATION_STRENGTHS))
        for s in CALIBRATION_STRENGTHS:
            code = calibration_code(s)
            self.assertTrue(luhn_valid(code) and code.startswith('99'))
            self.assertEqual(calibration_strength(code), s)

    def test_tiny_evaluation_run_and_exports(self):
        from unittest import mock

        from labels import evaluation
        from labels.management.commands.label_evaluate import markdown

        with mock.patch.object(evaluation, 'STRENGTHS', [5.0]), mock.patch.object(
            evaluation, 'SWEEPS', [('blur', 'Camera blur', 'σ px', 'blur', [1.0])]
        ):
            results = evaluation.run(LOGO, KEY, 5.0, samples=1)
        self.assertEqual(results['confusion']['encoded']['total'], 2)
        self.assertEqual(results['summary']['false_codes'], 0)
        self.assertIn('section,parameter', evaluation.to_csv(results))
        self.assertIn('Confusion matrix', markdown(results))


@override_settings(LABEL_SECRET=KEY)
class AdminToolPageTests(TestCase):
    def setUp(self):
        ChainConfig.objects.create(pk=1, mode='local')
        self.admin = User.objects.create_superuser(email='a@example.com', password='x', username='admin')
        self.client.force_login(self.admin)
        self.design = services.ensure_default_design()

    def test_pages_render(self):
        for url in [
            '/admin/labels/',
            '/admin/labels/designs/',
            f'/admin/labels/designs/{self.design.pk}/',
            '/admin/labels/calibration/',
            '/admin/labels/lab/',
            '/admin/labels/evaluation/',
            f'/admin/labels/designs/{self.design.pk}/sample.png',
            f'/labels/design/{self.design.pk}/original.png',
        ]:
            self.assertEqual(self.client.get(url).status_code, 200, url)

    def test_calibration_sheet_and_lab_scan(self):
        r = self.client.get('/admin/labels/calibration/sheet.pdf')
        self.assertEqual(r['Content-Type'], 'application/pdf')
        from labels.models import calibration_code

        code = calibration_code(5.0)
        enc = embed.encode(LOGO, code, KEY, 5.0)
        photo = simulate.print_and_photograph(enc, seed=12)
        self.client.post('/admin/labels/lab/', {'mode': 'decode', 'target': code, 'photos': jpeg_upload(photo)})
        scan = ScanRecord.objects.get()
        self.assertEqual((scan.result, scan.lab_correct), (ScanRecord.RESULT_CALIBRATION, True))
        report = services.calibration_report(self.design)
        self.assertEqual(next(r for r in report['rows'] if r['strength'] == 5.0)['ok'], 1)

    def test_upload_custom_design(self):
        buf = io.BytesIO()
        Image.fromarray(LOGO).resize((400, 400)).save(buf, format='PNG')
        logo = SimpleUploadedFile('stamp.png', buf.getvalue(), 'image/png')
        r = self.client.post('/admin/labels/designs/', {'name': 'Studio stamp', 'strength': '5', 'logo': logo})
        from labels.models import LabelDesign

        design = LabelDesign.objects.get(name='Studio stamp')
        self.assertRedirects(r, f'/admin/labels/designs/{design.pk}/')
        self.assertEqual(design.self_test['trials'], 3)
        self.client.post(f'/admin/labels/designs/{design.pk}/action/', {'action': 'default'})
        design.refresh_from_db()
        self.assertTrue(design.is_default)
