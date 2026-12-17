"""Certified product images: codec, automatic certification, downloads, verification, privacy."""

import io
import zipfile
from unittest import mock
from decimal import Decimal
from pathlib import Path

import cv2
import numpy as np
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase, override_settings
from PIL import Image, ImageDraw

from blockchain.models import ChainConfig
from customauth.models import User
from labels import image_index
from labels.models import ImageCertificate, ImageCheck
from labels.watermark import imagemark as im
from labels.watermark import metrics
from marketplace.models import Product, ProductImage
from marketplace.seed_art import render

KEY = im.image_key('unit-test')
PHOTO = np.asarray(Image.open(Path(__file__).resolve().parents[1] / 'marketplace/seed_assets/products/product_01.jpg')
                   .convert('RGB'))  # fmt: skip
VASE = np.asarray(Image.open(io.BytesIO(render({'shape': 'bud_vase', 'glaze': {'body': (150, 190, 160)}}, seed=3))))
MUG = np.asarray(Image.open(io.BytesIO(render({'shape': 'mug', 'glaze': {'body': (160, 140, 90), 'speckle': True}},
                                              seed=4))))  # fmt: skip


def jpeg(rgb, q=90):
    ok, b = cv2.imencode('.jpg', rgb[..., ::-1], [cv2.IMWRITE_JPEG_QUALITY, q])
    return cv2.imdecode(b, 1)[..., ::-1].copy()


def sticker(rgb):
    img = Image.fromarray(rgb.copy())
    w, h = img.size
    ImageDraw.Draw(img).rectangle([int(w * 0.55), int(h * 0.08), int(w * 0.92), int(h * 0.27)], fill=(220, 30, 40))
    return np.asarray(img)


def upload(rgb, name='photo.jpg'):
    buf = io.BytesIO()
    Image.fromarray(rgb).save(buf, 'JPEG', quality=92)
    return SimpleUploadedFile(name, buf.getvalue(), 'image/jpeg')


class PhotoCodecTests(SimpleTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.ref = im.Reference.build('photo', PHOTO)
        cls.code = '981234567890'
        cls.enc = im.encode_photo(PHOTO, cls.code, KEY)

    def check(self, query, code=None, edited=False):
        r = im.verify_photo(query, [self.ref], KEY)
        self.assertEqual(r.status, 'matched')
        self.assertEqual(r.code, code)
        self.assertEqual(r.edited_fraction >= 0.004 and bool(r.regions), edited, r.regions)
        return r

    def test_invisible(self):
        q = metrics.report(im.working_copy(PHOTO), self.enc)
        self.assertGreater(q['psnr'], 40)
        self.assertGreater(q['ssim'], 0.99)

    def test_survives_common_sharing(self):
        h, w = self.enc.shape[:2]
        self.check(jpeg(self.enc, 95), self.code)
        self.check(jpeg(cv2.resize(self.enc, (w // 2, h // 2), interpolation=cv2.INTER_AREA), 65), self.code)
        self.check(jpeg(self.enc[int(h * 0.06) : int(h * 0.94), int(w * 0.06) : int(w * 0.94)], 80), self.code)
        padded = cv2.copyMakeBorder(self.enc, 70, 40, 30, 30, cv2.BORDER_CONSTANT, value=(245, 245, 245))
        self.check(jpeg(padded, 85), self.code)

    def test_edit_detected_and_code_still_read(self):
        r = self.check(jpeg(sticker(self.enc)), self.code, edited=True)
        self.assertGreater(r.edited_fraction, 0.03)

    def test_original_has_no_code(self):
        self.check(jpeg(PHOTO), None)

    def test_unrelated_images(self):
        self.assertEqual(im.verify_photo(MUG, [self.ref], KEY).status, 'not_found')
        noise = (np.random.default_rng(0).random((700, 700, 3)) * 255).astype(np.uint8)
        self.assertEqual(im.verify_photo(noise, [self.ref], KEY).status, 'not_found')
        self.assertEqual(im.verify_photo(PHOTO[:100, :100], [self.ref], KEY).status, 'error')

    def test_textureless_whole_image_copy(self):
        ref = im.Reference.build('vase', VASE)
        enc = im.encode_photo(VASE, '985555555550', KEY)
        r = im.verify_photo(jpeg(cv2.resize(enc, (500, 500)), 70), [ref], KEY)
        self.assertEqual(r.code, '985555555550')

    def test_wrong_key_reads_nothing(self):
        self.assertIsNone(im.verify_photo(self.enc, [self.ref], im.image_key('other')).code)


@override_settings(LABEL_SECRET='unit-test')
class CertifiedImageFlowTests(TestCase):
    def setUp(self):
        image_index.reset()
        ChainConfig.objects.create(pk=1, mode='local')
        self.admin = User.objects.create_superuser(email='a@example.com', password='x', username='admin')
        self.potter = User.objects.create_user(email='p@example.com', password='x', username='potter',
                                               verified_email=True)  # fmt: skip
        self.buyer = User.objects.create_user(
            email='b@example.com', password='x', username='buyer', verified_email=True
        )
        self.product = Product.objects.create(unique_code='TC-IMG-1', name='Jar', creator=self.potter,
                                              current_owner=self.potter, current_price=Decimal('100'),
                                              is_approved=True, is_listed=True, status='active')  # fmt: skip
        self.pi = ProductImage.objects.create(product=self.product, image=ContentFile(upload(PHOTO).read(), 'p.jpg'))
        self.pi.refresh_from_db()

    def tearDown(self):
        image_index.reset()

    def test_upload_is_certified_automatically_and_original_untouched(self):
        cert = ImageCertificate.objects.get(product_image=self.pi, kind='display')
        self.assertTrue(cert.code.startswith('98'))
        self.assertTrue(self.pi.display_image)
        self.assertIn(self.pi.display_url, self.product.image_urls)
        with self.pi.image.open('rb') as fh:
            self.assertEqual(Image.open(fh).size, (PHOTO.shape[1], PHOTO.shape[0]))  # original kept as uploaded
        tiny = ProductImage.objects.create(
            product=self.product, image=ContentFile(upload(PHOTO[:80, :80]).read(), 't.jpg')
        )
        tiny.refresh_from_db()
        self.assertFalse(tiny.display_image)  # too small: shown as-is, no crash

    def test_display_copy_verifies_as_certified(self):
        with self.pi.display_image.open('rb') as fh:
            rgb = np.asarray(Image.open(fh).convert('RGB'))
        r = self.client.post('/verify/image/', {'image': upload(cv2.resize(rgb, (600, 450)))})
        check = ImageCheck.objects.get()
        self.assertRedirects(r, check.get_absolute_url())
        self.assertEqual(check.status, 'certified')
        self.assertEqual(check.product, self.product)
        page = self.client.get(check.get_absolute_url())
        self.assertContains(page, 'official TraceCraft listing')

    def test_personal_download_reuse_privacy_and_exif(self):
        self.client.force_login(self.buyer)
        r = self.client.get(f'/products/TC-IMG-1/photos/{self.pi.pk}/download/')
        data = b''.join(r.streaming_content)
        self.assertEqual(r['Content-Type'], 'image/jpeg')
        self.assertIn('TraceCraft', Image.open(io.BytesIO(data)).getexif().get(0x010E, ''))
        b''.join(self.client.get(f'/products/TC-IMG-1/photos/{self.pi.pk}/download/').streaming_content)
        cert = ImageCertificate.objects.get(kind='download')  # reused, not a second certificate
        self.assertEqual((cert.downloaded_by, cert.downloader_role, cert.download_count), (self.buyer, 'user', 2))
        # someone shares the buyer's copy; a stranger checks it
        self.client.logout()
        self.client.post('/verify/image/', {'image': upload(np.asarray(Image.open(io.BytesIO(data)).convert('RGB')))})
        check = ImageCheck.objects.get()
        self.assertEqual((check.status, check.certificate), ('certified', cert))
        page = self.client.get(check.get_absolute_url())
        self.assertContains(page, 'a TraceCraft member')
        self.assertNotContains(page, 'b@example.com')  # downloader identity is private
        self.client.force_login(self.potter)
        self.assertContains(self.client.get(check.get_absolute_url()), 'b@example.com')  # visible to the potter

    def test_interrupted_download_does_not_reuse_a_certificate_without_a_file(self):
        orphan = ImageCertificate.objects.create(
            code=ImageCertificate.generate_code(), kind='download', product_image=self.pi,
            product=self.product, product_code=self.product.unique_code, product_name=self.product.name,
            reference_name=self.pi.image.name, downloaded_by=self.buyer, downloader_role='user',
        )  # fmt: skip
        self.client.force_login(self.buyer)
        r = self.client.get(f'/products/TC-IMG-1/photos/{self.pi.pk}/download/')
        self.assertEqual(r['Content-Type'], 'image/jpeg')
        b''.join(r.streaming_content)
        self.assertFalse(ImageCertificate.objects.filter(pk=orphan.pk).exists())
        fresh = ImageCertificate.objects.get(kind='download')
        self.assertTrue(fresh.encoded_file)

    def test_download_keeps_no_row_when_the_file_cannot_be_written(self):
        self.client.force_login(self.buyer)
        with mock.patch('django.core.files.storage.filesystem.FileSystemStorage._save',
                        side_effect=PermissionError(13, 'Permission denied')):
            r = self.client.get(f'/products/TC-IMG-1/photos/{self.pi.pk}/download/', follow=True)
        self.assertContains(r, 'Could not prepare the image')
        self.assertFalse(ImageCertificate.objects.filter(kind='download').exists())

    def test_download_reports_a_missing_certified_file_instead_of_500(self):
        ImageCertificate.objects.create(
            code=ImageCertificate.generate_code(), kind='download', product_image=self.pi,
            product=self.product, product_code=self.product.unique_code, product_name=self.product.name,
            reference_name=self.pi.image.name, downloaded_by=self.buyer, downloader_role='user',
            encoded_file='certified/deleted-by-hand.jpg',
        )  # fmt: skip
        self.client.force_login(self.buyer)
        r = self.client.get(f'/products/TC-IMG-1/photos/{self.pi.pk}/download/', follow=True)
        self.assertContains(r, 'no longer available')

    def test_verify_keeps_the_result_when_the_thumbnail_cannot_be_stored(self):
        with self.pi.display_image.open('rb') as fh:
            rgb = np.asarray(Image.open(fh).convert('RGB'))
        with mock.patch('django.core.files.storage.filesystem.FileSystemStorage._save',
                        side_effect=PermissionError(13, 'Permission denied')):
            r = self.client.post('/verify/image/', {'image': upload(rgb)}, follow=True)
        check = ImageCheck.objects.get()
        self.assertEqual(check.status, 'certified')
        self.assertFalse(check.image)
        self.assertContains(r, 'official TraceCraft listing')

    def test_edited_copy_flagged(self):
        with self.pi.display_image.open('rb') as fh:
            rgb = np.asarray(Image.open(fh).convert('RGB'))
        self.client.post('/verify/image/', {'image': upload(sticker(rgb))})
        check = ImageCheck.objects.get()
        self.assertEqual(check.status, 'edited')
        self.assertTrue(check.overlay and check.regions)
        self.assertTrue(check.decoded_code)

    def test_original_upload_is_uncertified_and_unrelated_not_found(self):
        self.client.post('/verify/image/', {'image': upload(PHOTO)})
        self.client.post('/verify/image/', {'image': upload(MUG)})
        statuses = list(ImageCheck.objects.order_by('created_at').values_list('status', flat=True))
        self.assertEqual(statuses, ['uncertified', 'not_found'])

    def test_certificate_survives_photo_and_listing_removal(self):
        with self.pi.display_image.open('rb') as fh:
            rgb = np.asarray(Image.open(fh).convert('RGB'))
        self.pi.delete()
        self.product.delete()
        self.client.post('/verify/image/', {'image': upload(rgb)})
        check = ImageCheck.objects.get()
        self.assertEqual(check.status, 'certified')
        self.assertContains(self.client.get(check.get_absolute_url()), 'has since been removed')

    def test_permissions_rate_limit_and_bad_input(self):
        hidden = Product.objects.create(unique_code='TC-IMG-2', name='Hidden', creator=self.potter,
                                        current_owner=self.potter, current_price=Decimal('5'))  # fmt: skip
        hp = ProductImage.objects.create(product=hidden, image=ContentFile(upload(MUG).read(), 'm.jpg'))
        self.assertRedirects(self.client.get(f'/products/TC-IMG-2/photos/{hp.pk}/download/'), '/products/browse/',
                             fetch_redirect_response=False)  # fmt: skip
        self.client.force_login(self.buyer)
        r = self.client.get('/products/TC-IMG-1/photos/download-all/')
        self.assertEqual(r.status_code, 302)  # ZIP only for potter / owner / admin
        self.client.force_login(self.potter)
        r = self.client.get('/products/TC-IMG-1/photos/download-all/')
        self.assertEqual(r['Content-Type'], 'application/zip')
        self.assertIn('README.txt', zipfile.ZipFile(io.BytesIO(r.content)).namelist())
        self.client.logout()
        from labels import image_services

        with self.settings():
            old = image_services.ANON_DOWNLOADS_PER_HOUR
            image_services.ANON_DOWNLOADS_PER_HOUR = 0
            try:
                r = self.client.get(f'/products/TC-IMG-1/photos/{self.pi.pk}/download/', follow=True)
                self.assertContains(r, 'Too many downloads')
            finally:
                image_services.ANON_DOWNLOADS_PER_HOUR = old
        junk = SimpleUploadedFile('x.jpg', b'not an image', 'image/jpeg')
        self.assertEqual(self.client.post('/api/images/verify/', {'image': junk}).status_code, 400)
        junk = SimpleUploadedFile('x.jpg', b'not an image', 'image/jpeg')
        self.assertEqual(self.client.post('/verify/image/', {'image': junk}, follow=True).status_code, 200)
        r = self.client.post('/api/images/verify/', {'image': upload(PHOTO)})
        self.assertEqual(r.json()['status'], 'uncertified')

    def test_admin_page(self):
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get('/admin/labels/images/').status_code, 200)
        r = self.client.post('/admin/labels/images/', {'action': 'certify'}, follow=True)
        self.assertEqual(r.status_code, 200)


@override_settings(LABEL_SECRET='unit-test')
class FriendlyFeatureTests(TestCase):
    def setUp(self):
        image_index.reset()
        ChainConfig.objects.create(pk=1, mode='local')
        self.potter = User.objects.create_user(email='p@example.com', password='x', username='potter',
                                               verified_email=True)  # fmt: skip
        self.fan = User.objects.create_user(email='f@example.com', password='x', username='fan', verified_email=True)
        self.product = Product.objects.create(unique_code='TC-IMG-9', name='Bowl', creator=self.potter,
                                              current_owner=self.potter, current_price=Decimal('10'),
                                              is_approved=True, is_listed=True, status='active')  # fmt: skip
        self.pi = ProductImage.objects.create(product=self.product, image=ContentFile(upload(PHOTO).read(), 'b.jpg'))

    def tearDown(self):
        image_index.reset()

    def test_my_photos_and_private_redownload(self):
        self.client.force_login(self.fan)
        self.assertContains(self.client.get('/labels/my-photos/'), 'No certified photos yet')
        b''.join(self.client.get(f'/products/TC-IMG-9/photos/{self.pi.pk}/download/').streaming_content)
        cert = ImageCertificate.objects.get(kind='download')
        self.assertContains(self.client.get('/labels/my-photos/'), 'Bowl')
        self.assertEqual(self.client.get(f'/labels/my-photos/{cert.code}/download/')['Content-Type'], 'image/jpeg')
        self.client.force_login(self.potter)  # someone else's copy is not downloadable here
        self.assertEqual(self.client.get(f'/labels/my-photos/{cert.code}/download/').status_code, 404)

    def test_result_page_explains_and_rate_limit(self):
        self.client.post('/verify/image/', {'image': upload(MUG)})
        check = ImageCheck.objects.get()
        page = self.client.get(check.get_absolute_url())
        self.assertContains(page, 'What should I do?')
        self.assertContains(page, 'Not one of our photos')
        self.assertContains(page, 'Found in TraceCraft listings')
        from labels import image_views

        old = image_views.CHECKS_PER_HOUR
        image_views.CHECKS_PER_HOUR = 1
        try:
            r = self.client.post('/verify/image/', {'image': upload(MUG)}, follow=True)
            self.assertContains(r, 'try again a bit later')
            r = self.client.post('/api/images/verify/', {'image': upload(MUG)})
            self.assertEqual(r.status_code, 429)
        finally:
            image_views.CHECKS_PER_HOUR = old


@override_settings(LABEL_SECRET='unit-test')
class FailClosedImageTests(TestCase):
    """A decoded code is accepted only after validation against its own reference."""

    def setUp(self):
        self.matched = ImageCertificate.objects.create(
            code='981111111110', kind='display', product_code='TC-A', product_name='A',
            reference_name='products/a.jpg',
        )
        self.identified = ImageCertificate.objects.create(
            code='982222222220', kind='display', product_code='TC-B', product_name='B',
            reference_name='products/b.jpg',
        )

    def check(self, recheck):
        initial = im.PhotoResult(
            'matched', ref_id=self.matched.pk, code=self.identified.code, details={'match': 'features'}
        )
        from labels import image_index, image_services

        with (
            mock.patch.object(image_index, 'candidates', return_value=[(self.matched.pk, self.matched.reference_name)]),
            mock.patch.object(image_index, 'reference', return_value=object()),
            mock.patch.object(im, 'verify_photo', return_value=initial),
            mock.patch.object(im, 'verify_against') as verify_against,
        ):
            if isinstance(recheck, Exception):
                verify_against.side_effect = recheck
            else:
                verify_against.return_value = recheck
            check = image_services.check_image(upload(PHOTO))
        verify_against.assert_called_once()
        return check

    def assert_certificate_discarded(self, check):
        self.assertEqual(check.status, ImageCheck.STATUS_UNCERTIFIED)
        self.assertIsNone(check.certificate)
        self.assertEqual(check.decoded_code, '')
        self.assertEqual(check.matched_reference, self.matched.reference_name)
        self.assertEqual(check.details['certificate_recheck'], 'failed')

    def test_mismatched_reference_requires_successful_exact_recheck(self):
        recheck = im.PhotoResult(
            'matched', ref_id=self.identified.pk, code=self.identified.code, details={'match': 'features'}
        )
        check = self.check(recheck)
        self.assertEqual(check.status, ImageCheck.STATUS_CERTIFIED)
        self.assertEqual(check.certificate, self.identified)
        self.assertEqual(check.decoded_code, self.identified.code)
        self.assertEqual(check.matched_reference, self.identified.reference_name)

    def test_failed_recheck_discards_certificate(self):
        self.assert_certificate_discarded(self.check(im.PhotoResult('not_found', error_code='NO_MATCH')))

    def test_wrong_code_from_recheck_discards_certificate(self):
        recheck = im.PhotoResult('matched', ref_id=self.identified.pk, code='989999999990')
        self.assert_certificate_discarded(self.check(recheck))

    def test_lookalike_recheck_exception_discards_certificate(self):
        self.assert_certificate_discarded(self.check(RuntimeError('alignment failed')))
