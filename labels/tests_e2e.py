"""End-to-end journey through the whole system: accounts, marketplace,
blockchain and invisible security labels working together."""

import io
import re
from decimal import Decimal

import numpy as np
from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from PIL import Image

from blockchain import services as chain
from blockchain.models import ChainConfig, LedgerBlock
from customauth.models import User
from labels.models import ScanRecord, SecurityLabel
from labels.watermark import simulate
from marketplace.models import OwnershipTransfer, PlatformSettings, Product, RoyaltyPayment

KEY = 'e2e-key'
PW = 'Kiln-Fire-2026!'


def require_verification():
    """These journeys go through the emailed confirmation link, so turn the option on."""
    platform = PlatformSettings.load()
    platform.require_email_verification = True
    platform.save(update_fields=['require_email_verification'])


def png(color='orange', size=60):
    buf = io.BytesIO()
    Image.new('RGB', (size, size), color).save(buf, 'PNG')
    return SimpleUploadedFile('p.png', buf.getvalue(), 'image/png')


def photo_of(label, seed):
    with label.encoded_image.open('rb') as fh:
        rgb = np.asarray(Image.open(fh).convert('RGB'))
    buf = io.BytesIO()
    Image.fromarray(simulate.print_and_photograph(rgb, seed=seed)).save(buf, 'JPEG', quality=90)
    return SimpleUploadedFile('photo.jpg', buf.getvalue(), 'image/jpeg')


@override_settings(LABEL_SECRET=KEY)
class FullJourneyTests(TestCase):
    def setUp(self):
        ChainConfig.objects.create(pk=1, mode='local')
        require_verification()
        self.admin = User.objects.create_superuser(email='admin@example.com', password=PW, username='admin')

    def register(self, username):
        self.client.logout()
        self.client.post('/auth/register/', {'name': username.title(), 'username': username,
                                             'email': f'{username}@example.com', 'password': PW,
                                             'confirm_password': PW})  # fmt: skip
        link = re.search(r'/auth/confirm/[^/\s"]+/', mail.outbox[-1].body).group(0)
        self.client.get(link)
        user = User.objects.get(username=username)
        self.assertTrue(user.is_active and user.verified_email)
        return user

    def login(self, user):
        self.client.force_login(user)

    def verify(self, label, seed):
        self.client.logout()
        self.client.post('/verify/', {'photos': photo_of(label, seed)})
        return ScanRecord.objects.order_by('-created_at').first()

    def test_full_journey(self):
        potter = self.register('potter')
        buyer = self.register('buyer')
        collector = self.register('collector')

        # --- potter lists a piece -------------------------------------------------
        self.login(potter)
        self.client.post('/products/list/', {
            'name': 'Ash Tea Bowl', 'description': 'Wood fired', 'product_type': 'physical', 'current_price': '10000',
            'royalty_percentage': '10', 'condition': 'new', 'clay_body': 'stoneware', 'firing_technique': 'wood',
            'image1': png(),
        })  # fmt: skip
        product = Product.objects.get(name='Ash Tea Bowl')
        self.assertEqual(product.status, 'pending_approval')
        self.assertTrue(product.qr_code)
        # no label before approval
        r = self.client.post(f'/labels/issue/{product.unique_code}/', follow=True)
        self.assertFalse(SecurityLabel.objects.exists())
        self.assertContains(r, 'must be approved')

        # --- admin approves -> minted ---------------------------------------------
        self.login(self.admin)
        self.client.post(f'/admin/products/{product.pk}/approve/')
        product.refresh_from_db()
        self.assertTrue(product.is_listed and product.chain_token().is_minted)

        # --- potter issues the security label --------------------------------------
        self.login(potter)
        r = self.client.post(f'/labels/issue/{product.unique_code}/')
        label = SecurityLabel.objects.get(product=product)
        self.assertRedirects(r, f'/labels/{label.pk}/')
        self.assertTrue(label.anchor_tx and label.anchor_network == 'local')
        self.assertEqual(self.client.get(f'/labels/{label.pk}/sheet.pdf')['Content-Type'], 'application/pdf')
        self.assertContains(self.client.get(product.get_absolute_url()), 'Security label')

        # --- genuine scan while the potter owns it -----------------------------------
        scan = self.verify(label, 1)
        self.assertEqual((scan.result, scan.label_id), ('genuine', label.pk))

        # --- buyer purchases --------------------------------------------------------
        self.login(buyer)
        self.client.post(f'/orders/checkout/{product.unique_code}/confirm/')
        t1 = OwnershipTransfer.objects.get(product=product, to_user=buyer)
        self.assertEqual(t1.royalty_amount, 0)
        self.client.post(f'/orders/upload-receipt/{t1.pk}/', {'receipt': png('white')})
        self.login(potter)
        self.client.post(f'/orders/verify-receipt/{t1.pk}/', {'action': 'approve'})
        t1.refresh_from_db()
        product.refresh_from_db()
        self.assertEqual((t1.status, product.current_owner), ('completed', buyer))
        self.assertTrue(t1.has_blockchain_record())

        # the old owner may no longer revoke or re-issue the label
        r = self.client.post(f'/labels/{label.pk}/revoke/', follow=True)
        label.refresh_from_db()
        self.assertNotEqual(label.status, 'revoked')

        # --- label still genuine, now pointing at the new owner ----------------------
        scan = self.verify(label, 2)
        self.assertEqual(scan.result, 'genuine')
        trace = chain.verify_product(product)
        self.assertTrue(trace['valid'] and trace['owner_matches'])

        # --- resale with royalty ----------------------------------------------------
        self.login(buyer)
        self.client.post(
            f'/products/{product.unique_code}/resell/', {'current_price': '20000', 'condition': 'like_new'}
        )
        self.login(collector)
        self.client.post(f'/orders/checkout/{product.unique_code}/confirm/')
        t2 = OwnershipTransfer.objects.get(product=product, to_user=collector)
        self.assertEqual(t2.royalty_amount, Decimal('2000.00'))
        self.login(self.admin)
        self.client.post(f'/admin/transfers/{t2.pk}/resolve/', {'action': 'approve'})
        self.assertTrue(RoyaltyPayment.objects.filter(creator=potter, amount=Decimal('2000.00')).exists())
        r = self.client.get(f'/trace/{product.unique_code}/')
        self.assertTrue(r.context['verification']['owner_matches'])
        self.assertEqual(len(r.context['timeline']), 2)

        # --- the new owner revokes (lost label) and issues a fresh one ----------------
        self.login(collector)
        self.client.post(f'/labels/{label.pk}/revoke/', {'reason': 'lost'})
        label.refresh_from_db()
        self.assertEqual(label.status, 'revoked')
        self.assertEqual(self.verify(label, 3).result, 'suspicious')
        self.login(collector)
        self.client.post(f'/labels/issue/{product.unique_code}/')
        new_label = SecurityLabel.objects.get(product=product, status='issued')
        self.assertEqual(self.verify(new_label, 4).result, 'genuine')

        # --- a piece with a label cannot be deleted (keeps scans traceable) -----------
        self.login(self.admin)
        r = self.client.post(f'/admin/products/{product.pk}/delete/', follow=True)
        self.assertTrue(Product.objects.filter(pk=product.pk).exists())

        # --- tamper with the ledger: chain verification and the label anchor fail -----
        block = LedgerBlock.objects.get(action='label', payload__hash=new_label.anchor_hash)
        block.payload['product_code'] = 'FAKE'
        block.save()
        self.assertFalse(chain.verify_chain()['valid'])
        scan = self.verify(new_label, 5)
        self.assertEqual(scan.result, 'suspicious')

    def test_unapproved_and_deleted_items_with_labels(self):
        potter = self.register('maker')
        product = Product.objects.create(unique_code='TC-E2E-2', name='Cup', creator=potter, current_owner=potter,
                                         current_price=Decimal('500'))  # fmt: skip
        from marketplace import services as market

        ChainConfig.objects.filter(pk=1).update(enabled=False)  # blockchain switched off
        market.approve_product(product, self.admin)
        self.login(potter)
        self.client.post(f'/labels/issue/{product.unique_code}/')
        label = SecurityLabel.objects.get(product=product)
        self.assertEqual(label.anchor_tx, '')  # not anchored while the chain is off
        # creator tries to delete the (unsold, unminted) piece that has a label
        r = self.client.post(f'/products/{product.unique_code}/delete/', follow=True)
        self.assertEqual(r.status_code, 200)
        self.assertTrue(Product.objects.filter(pk=product.pk).exists())
        # scan still works and says the label is not anchored
        scan = self.verify(label, 9)
        self.assertEqual(scan.result, 'genuine')
        self.assertTrue(any('not anchored' in r for r in scan.reasons))

    def test_offline_ethereum_everything_still_works(self):
        ChainConfig.objects.filter(pk=1).update(mode='ethereum', rpc_url='http://127.0.0.1:1')
        potter = self.register('remote')
        product = Product.objects.create(unique_code='TC-E2E-3', name='Jar', creator=potter, current_owner=potter,
                                         current_price=Decimal('900'))  # fmt: skip
        from marketplace import services as market

        token = market.approve_product(product, self.admin)
        self.assertEqual(token.status, 'failed')  # queued for retry
        self.login(potter)
        self.client.post(f'/labels/issue/{product.unique_code}/')
        label = SecurityLabel.objects.get(product=product)
        self.assertEqual(self.verify(label, 11).decoder_status, 'ok')
        # a label anchored on Ethereum, scanned while the node is offline: genuine + note, not "suspicious"
        label.anchor_network, label.anchor_tx = 'ethereum', '0x' + 'ab' * 32
        label.save()
        scan = self.verify(label, 12)
        self.assertEqual(scan.result, 'genuine')
        self.assertTrue(any('could not be reached' in r for r in scan.reasons))
        self.login(self.admin)
        self.assertEqual(self.client.get('/admin/blockchain/').status_code, 200)

    def test_bad_uploads_never_crash(self):
        junk = SimpleUploadedFile('photo.jpg', b'not an image at all', 'image/jpeg')
        r = self.client.post('/api/labels/decode/', {'image': junk})
        self.assertEqual(r.status_code, 400)
        junk = SimpleUploadedFile('photo.jpg', b'not an image at all', 'image/jpeg')
        r = self.client.post('/api/labels/verify/', {'image': junk})
        self.assertEqual(r.status_code, 400)
        junk = SimpleUploadedFile('photo.jpg', b'not an image at all', 'image/jpeg')
        r = self.client.post('/verify/', {'photos': junk}, follow=True)
        self.assertEqual(r.status_code, 200)


@override_settings(LABEL_SECRET=KEY)
class MarketplaceEdgeCaseTests(TestCase):
    def setUp(self):
        ChainConfig.objects.create(pk=1, mode='local')
        self.admin = User.objects.create_superuser(email='admin@example.com', password=PW, username='admin')

    def test_login_before_email_confirmation_resends_link(self):
        require_verification()
        self.client.post('/auth/register/', {'name': 'New', 'username': 'newbie', 'email': 'newbie@example.com',
                                             'password': PW, 'confirm_password': PW})  # fmt: skip
        sent = len(mail.outbox)
        r = self.client.post('/auth/login/', {'email': 'newbie@example.com', 'password': PW}, follow=True)
        self.assertContains(r, 'confirm your email')
        self.assertEqual(len(mail.outbox), sent + 1)
        self.assertIn('/auth/confirm/', mail.outbox[-1].body)
        # deactivated (but verified) account gets a clear message, no email
        u = User.objects.create_user(email='off@example.com', password=PW, username='off', verified_email=True)
        u.is_active = False
        u.save()
        r = self.client.post('/auth/login/', {'email': 'off@example.com', 'password': PW}, follow=True)
        self.assertContains(r, 'deactivated')

    def test_digital_product_requires_file_and_buyer_downloads_it(self):
        seller = User.objects.create_user(email='s@example.com', password=PW, username='seller', verified_email=True)
        buyer = User.objects.create_user(email='b@example.com', password=PW, username='buyer', verified_email=True)
        self.client.force_login(seller)
        data = {'name': 'Glaze recipe pack', 'product_type': 'digital', 'current_price': '1500',
                'royalty_percentage': '5', 'condition': 'new'}  # fmt: skip
        r = self.client.post('/products/list/', data)
        self.assertContains(r, 'need a file')
        self.assertFalse(Product.objects.exists())
        data['digital_file'] = SimpleUploadedFile('recipes.pdf', b'%PDF-1.4 glaze recipes', 'application/pdf')
        self.client.post('/products/list/', data)
        product = Product.objects.get(name='Glaze recipe pack')
        self.assertTrue(product.digital_file)
        from marketplace import services as market

        market.approve_product(product, self.admin)
        self.client.force_login(buyer)
        self.client.post(f'/orders/checkout/{product.unique_code}/confirm/')
        t = OwnershipTransfer.objects.get(product=product)
        self.client.post(f'/orders/upload-receipt/{t.pk}/', {'receipt': png()})
        self.client.force_login(seller)
        self.client.post(f'/orders/verify-receipt/{t.pk}/', {'action': 'approve'})
        t.refresh_from_db()
        self.assertTrue(t.download_token)
        self.client.force_login(buyer)
        r = self.client.get(f'/orders/download/{t.download_token}/')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(b''.join(r.streaming_content), b'%PDF-1.4 glaze recipes')
