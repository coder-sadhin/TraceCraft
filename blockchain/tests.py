import os
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from types import SimpleNamespace
from unittest import mock, skipUnless

from django.db import DatabaseError, IntegrityError, close_old_connections, transaction
from django.test import TestCase, TransactionTestCase, override_settings
from web3.exceptions import TransactionNotFound

from blockchain import services as chain
from blockchain.backends.ethereum import EthereumBackend, price_minor_units
from blockchain.backends.local import LocalLedgerBackend
from blockchain.models import ChainConfig, ChainToken, ChainTransfer, LedgerBlock
from customauth.models import User
from marketplace.models import OwnershipTransfer, Product

PASSWORD = 'S0me-Strong-Passw0rd!'
ALICE = '0x1000000000000000000000000000000000000001'
BOB = '0x1000000000000000000000000000000000000002'
CAROL = '0x1000000000000000000000000000000000000003'


def user(name):
    return User.objects.create_user(email=f'{name}@example.com', username=name, password=PASSWORD, verified_email=True)


def product(code, creator, approved=True):
    return Product.objects.create(
        unique_code=code,
        name=code,
        creator=creator,
        current_owner=creator,
        current_price=Decimal('12.34'),
        is_approved=approved,
    )


def parallel(function, count=2):
    def guarded(value):
        close_old_connections()
        try:
            return function(value)
        finally:
            close_old_connections()

    with ThreadPoolExecutor(max_workers=count) as pool:
        return list(pool.map(guarded, range(count)))


class LocalLedgerConcurrencyTests(TransactionTestCase):
    reset_sequences = True

    def setUp(self):
        self.creator = user('ledger-creator')
        self.backend = LocalLedgerBackend()

    def test_concurrent_mints_have_unique_token_ids(self):
        products = [product(f'TC-CONCURRENT-{i}', self.creator) for i in range(4)]
        results = parallel(lambda i: self.backend.mint(products[i].unique_code, '', ALICE), len(products))
        self.assertEqual(sorted(result['token_id'] for result in results), [1, 2, 3, 4])
        self.assertEqual(LedgerBlock.objects.filter(action=LedgerBlock.ACTION_MINT).count(), 4)
        self.assertTrue(self.backend.verify()['valid'])

    def test_duplicate_product_mint_is_idempotent(self):
        results = parallel(lambda _: self.backend.mint('TC-ONE-MINT', '', ALICE), 4)
        self.assertEqual({result['token_id'] for result in results}, {1})
        self.assertEqual({result['transaction_hash'] for result in results}, {results[0]['transaction_hash']})
        self.assertEqual(LedgerBlock.objects.filter(action=LedgerBlock.ACTION_MINT).count(), 1)

    def test_competing_transfers_have_one_winner_and_replay_is_safe(self):
        minted = self.backend.mint('TC-COMPETING-TRANSFER', '', ALICE)

        def transfer(index):
            recipient = (BOB, CAROL)[index]
            try:
                return self.backend.transfer(
                    minted['token_id'], ALICE, recipient, Decimal('12.34'), operation_id=f'sale-{index}'
                )
            except RuntimeError as exc:
                return exc

        results = parallel(transfer)
        successes = [result for result in results if not isinstance(result, RuntimeError)]
        failures = [result for result in results if isinstance(result, RuntimeError)]
        self.assertEqual(len(successes), 1)
        self.assertEqual(len(failures), 1)
        winner = successes[0]
        operation_id = 'sale-0' if self.backend.owner_of(minted['token_id']) == BOB else 'sale-1'
        replayed = self.backend.transfer(
            minted['token_id'], ALICE, self.backend.owner_of(minted['token_id']), Decimal('12.34'),
            operation_id=operation_id,
        )
        self.assertEqual(replayed['transaction_hash'], winner['transaction_hash'])
        self.assertEqual(LedgerBlock.objects.filter(action=LedgerBlock.ACTION_TRANSFER).count(), 1)


class ChainRecoveryTests(TestCase):
    def setUp(self):
        ChainConfig.objects.create(pk=1, mode='local', enabled=True)
        self.creator = user('recovery-creator')
        self.buyer = user('recovery-buyer')
        self.product = product('TC-RECOVERY-1', self.creator)
        self.config = ChainConfig.load()

    def test_chain_success_database_failure_is_reconciled_without_duplicate_mint(self):
        original_save = ChainToken.save
        crashed = []

        def crash_save(token, *args, **kwargs):
            if token.status == ChainToken.STATUS_MINTED and not crashed:
                crashed.append(True)
                raise DatabaseError('simulated database loss after mint')
            return original_save(token, *args, **kwargs)

        with mock.patch.object(ChainToken, 'save', new=crash_save):
            with self.assertRaises(DatabaseError):
                chain.mint_product(self.product, self.config)
        token = ChainToken.objects.get(product=self.product, network='local')
        self.assertEqual(token.status, ChainToken.STATUS_PENDING)
        self.assertEqual(token.attempts, 1)
        self.assertEqual(LedgerBlock.objects.filter(action=LedgerBlock.ACTION_MINT).count(), 1)

        recovered = chain.mint_product(self.product, self.config)
        self.assertTrue(recovered.is_minted)
        self.assertEqual(recovered.token_id, 1)
        self.assertEqual(recovered.attempts, 2)
        self.assertEqual(LedgerBlock.objects.filter(action=LedgerBlock.ACTION_MINT).count(), 1)

    def test_chain_success_database_failure_is_reconciled_without_duplicate_transfer(self):
        token = chain.mint_product(self.product, self.config)
        sale = OwnershipTransfer.objects.create(
            product=self.product,
            from_user=self.creator,
            to_user=self.buyer,
            sale_price=Decimal('12.34'),
            status=OwnershipTransfer.STATUS_COMPLETED,
        )
        original_save = ChainTransfer.save
        crashed = []

        def crash_save(record, *args, **kwargs):
            if record.status == ChainTransfer.STATUS_CONFIRMED and not crashed:
                crashed.append(True)
                raise DatabaseError('simulated database loss after transfer')
            return original_save(record, *args, **kwargs)

        with mock.patch.object(ChainTransfer, 'save', new=crash_save):
            with self.assertRaises(DatabaseError):
                chain.sync_product(self.product)
        record = ChainTransfer.objects.get(ownership_transfer=sale)
        self.assertEqual(record.status, ChainTransfer.STATUS_PENDING)
        self.assertEqual(record.attempts, 1)
        self.assertEqual(LedgerBlock.objects.filter(action=LedgerBlock.ACTION_TRANSFER).count(), 1)

        token, records = chain.sync_product(self.product)
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0].status, ChainTransfer.STATUS_CONFIRMED)
        self.assertEqual(records[0].attempts, 2)
        self.assertEqual(token.current_owner_address, record.to_address)
        self.assertEqual(LedgerBlock.objects.filter(action=LedgerBlock.ACTION_TRANSFER).count(), 1)

    def test_transfer_intent_is_saved_before_backend_call(self):
        token = chain.mint_product(self.product, self.config)
        sale = OwnershipTransfer.objects.create(
            product=self.product,
            from_user=self.creator,
            to_user=self.buyer,
            sale_price=Decimal('12.34'),
            status=OwnershipTransfer.STATUS_COMPLETED,
        )
        backend = mock.Mock()

        def fail_transfer(*args, **kwargs):
            intent = ChainTransfer.objects.get(ownership_transfer=sale)
            self.assertEqual(intent.status, ChainTransfer.STATUS_PENDING)
            self.assertEqual(intent.attempts, 1)
            self.assertEqual(kwargs['operation_id'], sale.pk)
            raise RuntimeError('node unavailable')

        backend.transfer.side_effect = fail_transfer
        record = chain._record_transfer(token, sale, backend)
        self.assertEqual(record.status, ChainTransfer.STATUS_FAILED)
        self.assertEqual(record.attempts, 1)

    def test_token_id_and_transfer_intent_have_database_uniqueness(self):
        second = product('TC-RECOVERY-2', self.creator)
        first_token = ChainToken.objects.create(product=self.product, network='local', token_id=7)
        with self.assertRaises(IntegrityError), transaction.atomic():
            ChainToken.objects.create(product=second, network='local', token_id=7)
        sale = OwnershipTransfer.objects.create(
            product=self.product,
            from_user=self.creator,
            to_user=self.buyer,
            sale_price=Decimal('12.34'),
            status=OwnershipTransfer.STATUS_COMPLETED,
        )
        ChainTransfer.objects.create(token=first_token, ownership_transfer=sale)
        with self.assertRaises(IntegrityError), transaction.atomic():
            ChainTransfer.objects.create(token=first_token, ownership_transfer=sale)


class EthereumValidationTests(TestCase):
    def backend(self, block_number=12):
        backend = EthereumBackend.__new__(EthereumBackend)
        backend.config = SimpleNamespace(chain_id=1337, contract_address=ALICE)
        backend.w3 = mock.Mock()
        backend.w3.eth.block_number = block_number
        backend.operator = mock.Mock(return_value=ALICE)
        backend._require_connection = mock.Mock()
        return backend

    def receipt(self, **changes):
        value = {'blockNumber': 10, 'status': 1, 'from': ALICE, 'to': ALICE}
        value.update(changes)
        return value

    def test_price_is_converted_to_exact_minor_units(self):
        self.assertEqual(price_minor_units(Decimal('12.34')), 1234)
        self.assertEqual(price_minor_units('0.01'), 1)
        self.assertEqual(price_minor_units(0), 0)
        with self.assertRaises(ValueError):
            price_minor_units(Decimal('1.001'))
        with self.assertRaises(ValueError):
            price_minor_units(Decimal('NaN'))

    @override_settings(BLOCKCHAIN_CONFIRMATIONS=3)
    def test_receipt_must_be_successful_mined_and_confirmed(self):
        backend = self.backend(block_number=12)
        backend._validate_receipt(self.receipt(), sender=ALICE, recipient=ALICE)
        with self.assertRaisesRegex(RuntimeError, 'reverted'):
            backend._validate_receipt(self.receipt(status=0))
        with self.assertRaisesRegex(RuntimeError, 'not been mined'):
            backend._validate_receipt(self.receipt(blockNumber=None))
        with self.assertRaisesRegex(RuntimeError, 'sender'):
            backend._validate_receipt(self.receipt(), sender=BOB)
        with self.assertRaisesRegex(RuntimeError, 'recipient'):
            backend._validate_receipt(self.receipt(), recipient=BOB)
        backend.w3.eth.block_number = 10
        with self.assertRaisesRegex(RuntimeError, 'confirmations'):
            backend._validate_receipt(self.receipt())

    def anchor(self, tx_changes=None, receipt_changes=None, block_number=12):
        backend = self.backend(block_number)
        tx = {
            'input': bytes.fromhex('ab' * 32),
            'blockNumber': 10,
            'chainId': 1337,
            'from': ALICE,
            'to': ALICE,
        }
        tx.update(tx_changes or {})
        backend.w3.eth.get_transaction.return_value = tx
        backend.w3.eth.get_transaction_receipt.return_value = self.receipt(**(receipt_changes or {}))
        return backend.find_anchor('ab' * 32, '0xanchor')

    @override_settings(BLOCKCHAIN_CONFIRMATIONS=3)
    def test_anchor_verifies_data_origin_receipt_and_confirmations(self):
        self.assertTrue(self.anchor()['valid'])
        cases = [
            ({'input': b'wrong'}, {}, 'data'),
            ({'chainId': 1}, {}, 'chain ID'),
            ({'from': BOB}, {}, 'sender'),
            ({'to': BOB}, {}, 'recipient'),
            ({'blockNumber': None}, {'blockNumber': None}, 'mined'),
            ({}, {'status': 0}, 'reverted'),
        ]
        for tx, receipt, reason in cases:
            with self.subTest(reason=reason):
                result = self.anchor(tx, receipt)
                self.assertFalse(result['valid'])
                self.assertIn(reason, result['reason'])
        backend = self.backend(block_number=10)
        backend.w3.eth.get_transaction.return_value = {
            'input': bytes.fromhex('ab' * 32), 'blockNumber': 10, 'chainId': 1337, 'from': ALICE, 'to': ALICE,
        }
        backend.w3.eth.get_transaction_receipt.return_value = self.receipt()
        result = backend.find_anchor('ab' * 32, '0xanchor')
        self.assertFalse(result['valid'])
        self.assertIn('confirmations', result['reason'])

    def test_missing_anchor_returns_none(self):
        backend = self.backend()
        backend.w3.eth.get_transaction.side_effect = TransactionNotFound('missing')
        self.assertIsNone(backend.find_anchor('ab' * 32, '0xmissing'))


@skipUnless(os.getenv('GANACHE_TESTS') == '1', 'Set GANACHE_TESTS=1 with Ganache on port 8545')
class GanacheIntegrationTests(TestCase):
    def test_deploy_idempotent_operations_and_anchor_verification(self):
        config = ChainConfig(mode='ethereum', rpc_url='http://127.0.0.1:8545', chain_id=1337)
        backend = EthereumBackend(config)
        deployed = backend.deploy()
        config.contract_address = deployed['contract_address']
        config.deployer_address = deployed['deployer']
        backend._contract = None
        first = backend.mint('TC-GANACHE-RECOVERY', '', ALICE)
        second = backend.mint('TC-GANACHE-RECOVERY', '', ALICE)
        self.assertEqual(first['token_id'], second['token_id'])
        self.assertEqual(backend.contract.functions.totalSupply().call(), 1)
        transfer = backend.transfer(first['token_id'], ALICE, BOB, Decimal('12.34'), operation_id=1)
        replay = backend.transfer(first['token_id'], ALICE, BOB, Decimal('12.34'), operation_id=1)
        self.assertEqual(transfer['transaction_hash'], replay['transaction_hash'])
        self.assertEqual(backend.owner_of(first['token_id']).lower(), BOB.lower())
        anchored = backend.anchor('label', 'ab' * 32)
        self.assertTrue(backend.find_anchor('ab' * 32, anchored['transaction_hash'])['valid'])
