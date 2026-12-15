import io
from decimal import Decimal

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from PIL import Image

from blockchain import services as chain
from blockchain.models import ChainConfig, LedgerBlock
from customauth.models import User
from marketplace import services
from marketplace.models import OwnershipTransfer, Product, RoyaltyPayment

PASSWORD = 'S0me-Strong-Passw0rd!'


def png():
    buf = io.BytesIO()
    Image.new('RGB', (20, 20), 'orange').save(buf, 'PNG')
    return SimpleUploadedFile('r.png', buf.getvalue(), 'image/png')


class MarketplaceFlowTests(TestCase):
    def setUp(self):
        ChainConfig.objects.create(pk=1, mode='local')
        self.admin = User.objects.create_superuser(email='admin@example.com', password=PASSWORD, username='admin')
        mk = lambda name: User.objects.create_user(  # noqa: E731
            email=f'{name}@example.com', password=PASSWORD, username=name, verified_email=True
        )
        self.potter, self.buyer, self.collector = mk('potter'), mk('buyer'), mk('collector')
        self.product = Product.objects.create(
            unique_code='TC-TEST-1',
            name='Tea Bowl',
            creator=self.potter,
            current_owner=self.potter,
            current_price=Decimal('10000'),
            royalty_percentage=Decimal('10'),
        )

    def buy(self, product, buyer):
        t = services.start_checkout(product, buyer)
        t.status = OwnershipTransfer.STATUS_PENDING_VERIFICATION
        t.save()
        services.complete_transfer(t, self.admin)
        t.refresh_from_db()
        product.refresh_from_db()
        return t

    def test_approve_mints_on_local_ledger(self):
        token = services.approve_product(self.product, self.admin)
        self.assertTrue(token.is_minted)
        self.assertEqual(token.token_id, 1)
        self.assertTrue(chain.verify_chain()['valid'])

    def test_first_sale_has_no_royalty_and_resale_pays_creator(self):
        services.approve_product(self.product, self.admin)
        t1 = self.buy(self.product, self.buyer)
        self.assertEqual(t1.royalty_amount, 0)
        self.assertEqual(t1.platform_fee, Decimal('300.00'))
        self.assertEqual(self.product.current_owner, self.buyer)
        self.assertTrue(t1.has_blockchain_record())

        self.product.is_listed, self.product.status = True, Product.STATUS_ACTIVE
        self.product.current_price = Decimal('20000')
        self.product.save()
        t2 = self.buy(self.product, self.collector)
        self.assertEqual(t2.royalty_amount, Decimal('2000.00'))
        self.assertEqual(t2.seller_receives(), Decimal('17400.00'))
        self.assertTrue(RoyaltyPayment.objects.filter(creator=self.potter, amount=Decimal('2000.00')).exists())
        result = chain.verify_product(self.product)
        self.assertTrue(result['valid'] and result['owner_matches'])

    def test_cannot_buy_own_or_reserved_product(self):
        services.approve_product(self.product, self.admin)
        with self.assertRaises(ValueError):
            services.start_checkout(self.product, self.potter)
        services.start_checkout(self.product, self.buyer)
        with self.assertRaises(ValueError):
            services.start_checkout(Product.objects.get(pk=self.product.pk), self.collector)

    def test_rejected_payment_relists_product(self):
        services.approve_product(self.product, self.admin)
        t = services.start_checkout(self.product, self.buyer)
        services.reject_transfer(t, self.potter, 'No payment received')
        self.product.refresh_from_db()
        self.assertTrue(self.product.is_listed)
        self.assertEqual(Product.STATUS_ACTIVE, self.product.status)

    def test_tampering_with_ledger_is_detected(self):
        services.approve_product(self.product, self.admin)
        self.buy(self.product, self.buyer)
        block = LedgerBlock.objects.get(action=LedgerBlock.ACTION_TRANSFER)
        block.payload['price'] = '1'
        block.save()
        result = chain.verify_chain()
        self.assertFalse(result['valid'])
        self.assertEqual(result['broken_at'], block.index)
        self.assertFalse(chain.verify_product(self.product)['valid'])

    def test_offline_ethereum_does_not_break_sale(self):
        services.approve_product(self.product, self.admin)
        ChainConfig.objects.filter(pk=1).update(mode='ethereum', rpc_url='http://127.0.0.1:1')
        t = self.buy(self.product, self.buyer)
        self.assertEqual(t.status, OwnershipTransfer.STATUS_COMPLETED)
        self.assertFalse(chain.current_token(self.product).is_minted)

    def test_views_receipt_upload_and_seller_verify(self):
        services.approve_product(self.product, self.admin)
        self.client.force_login(self.buyer)
        self.client.post(f'/orders/checkout/{self.product.unique_code}/confirm/')
        t = OwnershipTransfer.objects.get()
        self.client.post(f'/orders/upload-receipt/{t.pk}/', {'receipt': png()})
        t.refresh_from_db()
        self.assertEqual(t.status, OwnershipTransfer.STATUS_PENDING_VERIFICATION)
        self.client.force_login(self.potter)
        self.client.post(f'/orders/verify-receipt/{t.pk}/', {'action': 'approve'})
        t.refresh_from_db()
        self.assertEqual(t.status, OwnershipTransfer.STATUS_COMPLETED)
        r = self.client.get(f'/trace/{self.product.unique_code}/')
        self.assertContains(r, 'Blockchain Verified Authenticity')

    def test_admin_panel_requires_admin(self):
        self.client.force_login(self.buyer)
        self.assertRedirects(self.client.get('/admin/'), '/', fetch_redirect_response=False)
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get('/admin/blockchain/').status_code, 200)
