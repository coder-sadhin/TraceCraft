"""Built-in hash-chained ledger.

Every mint/transfer is appended as a block whose hash covers its content and the
previous block's hash, so any edit to a stored block is detectable. Needs no
external services, which makes it the default for development and demos.
"""

import hashlib
import json
import time
from decimal import Decimal

from django.db import IntegrityError, OperationalError, transaction
from django.utils import timezone

from blockchain.models import LedgerBlock

GENESIS_PREV = '0x' + '0' * 64


def _canonical(payload):
    return json.dumps(payload, sort_keys=True, separators=(',', ':'), default=str)


def compute_block_hash(index, timestamp, action, payload, previous_hash):
    raw = f'{index}|{timestamp}|{action}|{_canonical(payload)}|{previous_hash}'
    return '0x' + hashlib.sha256(raw.encode()).hexdigest()


def compute_tx_hash(index, action, payload, timestamp):
    raw = f'tx|{index}|{action}|{_canonical(payload)}|{timestamp}'
    return '0x' + hashlib.sha256(raw.encode()).hexdigest()


class LocalLedgerBackend:
    name = 'local'
    label = 'Local ledger'

    # --- block plumbing ------------------------------------------------------
    def _ensure_genesis(self):
        if not LedgerBlock.objects.exists():
            self._write(0, LedgerBlock.ACTION_GENESIS, {'message': 'TraceCraft ledger genesis'}, GENESIS_PREV)

    def _write(self, index, action, payload, previous_hash):
        ts = timezone.now().isoformat()
        return LedgerBlock.objects.create(
            index=index,
            timestamp=ts,
            action=action,
            payload=payload,
            previous_hash=previous_hash,
            block_hash=compute_block_hash(index, ts, action, payload, previous_hash),
            tx_hash=compute_tx_hash(index, action, payload, ts),
        )

    def _append(self, action, payload=None, prepare=None):
        for attempt in range(20):
            try:
                with transaction.atomic():
                    self._ensure_genesis()
                    last = LedgerBlock.objects.select_for_update().order_by('-index').first()
                    if prepare is not None:
                        prepared = prepare()
                        if isinstance(prepared, LedgerBlock):
                            return prepared
                        payload = prepared
                    return self._write(last.index + 1, action, payload, last.block_hash)
            except IntegrityError:  # a concurrent append took the same index or hash
                if attempt == 19:
                    break
            except OperationalError as exc:
                if not any(word in str(exc).lower() for word in ('locked', 'busy')) or attempt == 19:
                    raise
            time.sleep(min(0.01 * (attempt + 1), 0.1))
        raise RuntimeError('Could not append block to ledger (too much contention).')

    @staticmethod
    def _result(block, **extra):
        return {
            'transaction_hash': block.tx_hash,
            'block_number': block.index,
            'gas_used': 0,
            'block_hash': block.block_hash,
            **extra,
        }

    # --- public API ----------------------------------------------------------
    def is_connected(self):
        return True

    def status(self):
        last = LedgerBlock.objects.order_by('-index').first()
        return {
            'connected': True,
            'block_number': last.index if last else 0,
            'contract_ready': True,
            'contract_address': '',
            'detail': 'Built-in ledger stored in the project database.',
        }

    def mint(self, product_code, metadata_uri, creator_address):
        def prepare():
            existing = LedgerBlock.objects.filter(
                action=LedgerBlock.ACTION_MINT, payload__product_code=product_code
            ).first()
            if existing:
                return existing
            token_id = LedgerBlock.objects.filter(action=LedgerBlock.ACTION_MINT).count() + 1
            return {
                'token_id': token_id,
                'product_code': product_code,
                'metadata_uri': metadata_uri,
                'creator': creator_address,
            }

        block = self._append(LedgerBlock.ACTION_MINT, prepare=prepare)
        return self._result(block, token_id=block.payload['token_id'])

    def owner_of(self, token_id):
        last = (
            LedgerBlock.objects.filter(action=LedgerBlock.ACTION_TRANSFER, payload__token_id=token_id)
            .order_by('-index')
            .first()
        )
        if last:
            return last.payload['to']
        mint = LedgerBlock.objects.filter(action=LedgerBlock.ACTION_MINT, payload__token_id=token_id).first()
        return mint.payload['creator'] if mint else None

    def transfer(self, token_id, from_address, to_address, price, operation_id=None):
        def prepare():
            if operation_id is not None:
                existing = LedgerBlock.objects.filter(
                    action=LedgerBlock.ACTION_TRANSFER, payload__operation_id=str(operation_id)
                ).first()
                if existing:
                    saved = existing.payload
                    same_operation = (
                        int(saved['token_id']) == int(token_id)
                        and saved['from'].lower() == from_address.lower()
                        and saved['to'].lower() == to_address.lower()
                        and Decimal(str(saved['price'])) == Decimal(str(price))
                    )
                    if not same_operation:
                        raise RuntimeError(f'Ledger operation {operation_id} has different transfer details.')
                    return existing
            owner = self.owner_of(token_id)
            if owner is None:
                raise RuntimeError(f'Token {token_id} does not exist on the ledger.')
            if owner.lower() != from_address.lower():
                raise RuntimeError(f'Ledger owner of token {token_id} is {owner}, not {from_address}.')
            if owner.lower() == to_address.lower():
                raise RuntimeError('Self transfer is not allowed.')
            payload = {
                'token_id': int(token_id),
                'from': from_address,
                'to': to_address,
                'price': str(price),
            }
            if operation_id is not None:
                payload['operation_id'] = str(operation_id)
            return payload

        block = self._append(LedgerBlock.ACTION_TRANSFER, prepare=prepare)
        return self._result(block)

    def anchor(self, kind, data_hash, meta=None):
        """Record an arbitrary hash (e.g. a security label) on the ledger."""
        block = self._append(LedgerBlock.ACTION_LABEL, {'kind': kind, 'hash': data_hash, **(meta or {})})
        return self._result(block)

    def find_anchor(self, data_hash):
        block = LedgerBlock.objects.filter(action=LedgerBlock.ACTION_LABEL, payload__hash=data_hash).first()
        if not block:
            return None
        previous = LedgerBlock.objects.filter(index=block.index - 1).first()
        problem = self.check_block(block, previous)
        return {'transaction_hash': block.tx_hash, 'block_number': block.index, 'valid': problem is None,
                'reason': problem or ''}

    # --- verification --------------------------------------------------------
    @staticmethod
    def check_block(block, previous):
        expected = compute_block_hash(block.index, block.timestamp, block.action, block.payload, block.previous_hash)
        if expected != block.block_hash:
            return 'block content does not match its hash (data was modified)'
        if previous is not None and block.previous_hash != previous.block_hash:
            return 'link to previous block is broken'
        if previous is None and block.index == 0 and block.previous_hash != GENESIS_PREV:
            return 'genesis block is invalid'
        return None

    def verify(self):
        previous = None
        checked = 0
        for block in LedgerBlock.objects.order_by('index').iterator():
            if previous is not None and block.index != previous.index + 1:
                return {
                    'valid': False,
                    'checked': checked,
                    'broken_at': block.index,
                    'reason': f'block #{previous.index + 1} is missing',
                }
            problem = self.check_block(block, previous)
            if problem:
                return {'valid': False, 'checked': checked, 'broken_at': block.index, 'reason': problem}
            previous = block
            checked += 1
        return {'valid': True, 'checked': checked, 'broken_at': None, 'reason': ''}

    def verify_token(self, token_id):
        """Check every block touching this token (and its link to the block before it)."""
        blocks = LedgerBlock.objects.filter(payload__token_id=token_id).order_by('index')
        for block in blocks:
            previous = LedgerBlock.objects.filter(index=block.index - 1).first()
            problem = self.check_block(block, previous)
            if problem:
                return {'valid': False, 'reason': f'Block #{block.index}: {problem}'}
        if not blocks.exists():
            return {'valid': False, 'reason': 'Token not found on the ledger'}
        return {'valid': True, 'reason': '', 'owner': self.owner_of(token_id)}
