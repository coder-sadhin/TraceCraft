"""Ethereum backend using the ProductRegistry Solidity contract via Web3.

Designed for Ganache in development: account[0] is unlocked and acts as the
registry owner, so transactions use transact() without manual signing.
"""

import json
from decimal import Decimal
from pathlib import Path

from django.conf import settings

CONTRACT_DIR = Path(__file__).resolve().parent.parent / 'contracts'


def price_minor_units(price):
    value = Decimal(str(price))
    minor = value * 100
    if not minor.is_finite() or minor != minor.to_integral_value():
        raise ValueError('Price must be a finite amount with at most two decimal places.')
    return int(minor)


def load_abi():
    return json.loads((CONTRACT_DIR / 'ProductRegistry.abi.json').read_text())


def load_bytecode():
    from blockchain.contracts.bytecode import CONTRACT_BYTECODE

    return CONTRACT_BYTECODE


class EthereumBackend:
    name = 'ethereum'
    label = 'Ethereum / Ganache'

    def __init__(self, config):
        self.config = config
        try:
            from web3 import Web3
        except ImportError as exc:  # pragma: no cover
            raise RuntimeError('web3 is not installed. Run: pip install web3') from exc
        self.Web3 = Web3
        self.w3 = Web3(Web3.HTTPProvider(config.rpc_url, request_kwargs={'timeout': 5}))
        self._contract = None

    # --- connection ----------------------------------------------------------
    def is_connected(self):
        try:
            return self.w3.is_connected()
        except Exception:
            return False

    def _require_connection(self):
        if not self.is_connected():
            raise RuntimeError(
                f'Cannot reach the Ethereum node at {self.config.rpc_url}. ' 'Start it with: npm run chain'
            )
        actual_chain_id = int(self.w3.eth.chain_id)
        if actual_chain_id != int(self.config.chain_id):
            raise RuntimeError(f'Ethereum chain ID is {actual_chain_id}, expected {self.config.chain_id}.')

    def _validate_receipt(self, receipt, sender=None, recipient=None):
        if receipt['blockNumber'] is None:
            raise RuntimeError('Transaction has not been mined.')
        if receipt['status'] != 1:
            raise RuntimeError('Transaction reverted on-chain.')
        required = int(getattr(settings, 'BLOCKCHAIN_CONFIRMATIONS', 1))
        confirmations = max(0, int(self.w3.eth.block_number) - int(receipt['blockNumber']) + 1)
        if confirmations < required:
            raise RuntimeError(f'Transaction has {confirmations} confirmations; {required} required.')
        if sender and (not receipt['from'] or receipt['from'].lower() != sender.lower()):
            raise RuntimeError('Transaction sender does not match the blockchain operator.')
        if recipient is not None:
            actual = receipt['to'] or ''
            expected = recipient or ''
            if actual.lower() != expected.lower():
                raise RuntimeError('Transaction recipient does not match the expected contract or account.')

    def _wait_for_receipt(self, tx_hash, sender=None, recipient=None):
        receipt = self.w3.eth.wait_for_transaction_receipt(tx_hash, timeout=60)
        self._validate_receipt(receipt, sender=sender, recipient=recipient)
        return receipt

    def operator(self):
        accounts = self.w3.eth.accounts
        if not accounts:
            raise RuntimeError('The node has no unlocked accounts (expected Ganache).')
        return accounts[0]

    def contract_code_exists(self):
        if not self.config.contract_address:
            return False
        code = self.w3.eth.get_code(self.w3.to_checksum_address(self.config.contract_address))
        return len(code) > 0

    @property
    def contract(self):
        if self._contract is None:
            if not self.config.contract_address:
                raise RuntimeError('Contract is not deployed yet. Deploy it from the blockchain panel.')
            self._contract = self.w3.eth.contract(
                address=self.w3.to_checksum_address(self.config.contract_address), abi=load_abi()
            )
        return self._contract

    def status(self):
        connected = self.is_connected()
        info = {
            'connected': connected,
            'block_number': 0,
            'contract_ready': False,
            'contract_address': self.config.contract_address,
            'detail': '',
        }
        if not connected:
            info['detail'] = f'Node not reachable at {self.config.rpc_url}. Run "npm run chain".'
            return info
        info['block_number'] = self.w3.eth.block_number
        if not self.config.contract_address:
            info['detail'] = 'Connected. Contract not deployed yet.'
        elif not self.contract_code_exists():
            info['detail'] = (
                'Contract code not found at the saved address — the node was probably ' 'reset. Deploy again.'
            )
        else:
            info['contract_ready'] = True
            info['detail'] = 'Connected and contract ready.'
        return info

    # --- transactions --------------------------------------------------------
    def _send(self, fn, gas=500_000):
        self._require_connection()
        operator = self.operator()
        tx_hash = fn.transact({'from': operator, 'gas': gas})
        receipt = self._wait_for_receipt(tx_hash, sender=operator, recipient=self.config.contract_address)
        return receipt, {
            'transaction_hash': self.w3.to_hex(tx_hash),
            'block_number': receipt.blockNumber,
            'gas_used': receipt.gasUsed,
        }

    def deploy(self):
        self._require_connection()
        factory = self.w3.eth.contract(abi=load_abi(), bytecode=load_bytecode())
        operator = self.operator()
        tx_hash = factory.constructor().transact({'from': operator, 'gas': 3_000_000})
        receipt = self._wait_for_receipt(tx_hash, sender=operator, recipient=None)
        if not receipt.contractAddress:
            raise RuntimeError('Deployment receipt contains no contract address.')
        return {
            'contract_address': receipt.contractAddress,
            'deployer': operator,
            'transaction_hash': self.w3.to_hex(tx_hash),
            'block_number': receipt.blockNumber,
        }

    @staticmethod
    def _event_result(event):
        tx_hash = event['transactionHash']
        return {
            'transaction_hash': tx_hash.hex() if hasattr(tx_hash, 'hex') else str(tx_hash),
            'block_number': event['blockNumber'],
            'gas_used': None,
        }

    def find_mint(self, product_code):
        try:
            data = self.contract.functions.getProductByCode(product_code).call()
        except Exception:
            return None
        if not data or not int(data[0]):
            return None
        result = {'token_id': int(data[0]), 'transaction_hash': '', 'block_number': None, 'gas_used': None}
        events = self.contract.events.ProductMinted().get_logs(from_block=0, to_block='latest')
        for event in events:
            if event['args']['productCode'] == product_code:
                result.update(self._event_result(event))
        return result

    def find_transfer(self, token_id, from_address, to_address, minor_units):
        events = self.contract.events.OwnershipTransferred().get_logs(from_block=0, to_block='latest')
        matches = [
            event
            for event in events
            if int(event['args']['tokenId']) == int(token_id)
            and event['args']['from'].lower() == from_address.lower()
            and event['args']['to'].lower() == to_address.lower()
            and int(event['args']['price']) == minor_units
        ]
        return self._event_result(matches[-1]) if matches else None

    def mint(self, product_code, metadata_uri, creator_address):
        creator = self.w3.to_checksum_address(creator_address)
        existing = self.find_mint(product_code)
        if existing:
            return existing
        try:
            receipt, result = self._send(self.contract.functions.mintProduct(product_code, metadata_uri, creator))
        except Exception:
            existing = self.find_mint(product_code)
            if existing:
                return existing
            raise
        events = self.contract.events.ProductMinted().process_receipt(receipt)
        if not events:
            raise RuntimeError('Mint transaction emitted no ProductMinted event.')
        result['token_id'] = int(events[0]['args']['tokenId'])
        return result

    def transfer(self, token_id, from_address, to_address, price, operation_id=None):
        minor_units = price_minor_units(price)
        on_chain_owner = self.owner_of(token_id)
        if on_chain_owner is None:
            raise RuntimeError(f'Token {token_id} does not exist on-chain.')
        if on_chain_owner.lower() == to_address.lower():
            existing = self.find_transfer(token_id, from_address, to_address, minor_units)
            if existing:
                return existing
            raise RuntimeError('Self transfer is not allowed.')
        if on_chain_owner.lower() != from_address.lower():
            raise RuntimeError(f'On-chain owner of token {token_id} is {on_chain_owner}, not {from_address}.')
        to = self.w3.to_checksum_address(to_address)
        try:
            _, result = self._send(self.contract.functions.transferOwnership(int(token_id), to, minor_units))
            return result
        except Exception:
            existing = self.find_transfer(token_id, from_address, to_address, minor_units)
            if existing:
                return existing
            raise

    def anchor(self, kind, data_hash, meta=None):
        """Anchor a hash on-chain as the data of a zero-value transaction to the operator itself."""
        self._require_connection()
        op = self.operator()
        tx_hash = self.w3.eth.send_transaction(
            {'from': op, 'to': op, 'value': 0, 'gas': 60_000, 'data': '0x' + data_hash.removeprefix('0x')}
        )
        receipt = self._wait_for_receipt(tx_hash, sender=op, recipient=op)
        return {
            'transaction_hash': self.w3.to_hex(tx_hash),
            'block_number': receipt.blockNumber,
            'gas_used': receipt.gasUsed,
        }

    def find_anchor(self, data_hash, tx_hash=''):
        if not tx_hash:
            return None
        self._require_connection()
        from web3.exceptions import TransactionNotFound

        try:
            tx = self.w3.eth.get_transaction(tx_hash)
            receipt = self.w3.eth.get_transaction_receipt(tx_hash)
        except TransactionNotFound:
            return None
        result = {'transaction_hash': tx_hash, 'block_number': tx['blockNumber'], 'valid': False, 'reason': ''}
        if tx['blockNumber'] is None or receipt['blockNumber'] is None:
            result['reason'] = 'transaction has not been mined'
            return result
        data = tx['input'].hex() if hasattr(tx['input'], 'hex') else str(tx['input'])
        if data.removeprefix('0x').lower() != data_hash.removeprefix('0x').lower():
            result['reason'] = 'on-chain data does not match'
            return result
        if tx.get('chainId') is None or int(tx['chainId']) != int(self.config.chain_id):
            result['reason'] = 'transaction chain ID does not match'
            return result
        operator = self.operator()
        if not tx['from'] or tx['from'].lower() != operator.lower():
            result['reason'] = 'transaction sender is not the blockchain operator'
            return result
        if not tx['to'] or tx['to'].lower() != operator.lower():
            result['reason'] = 'transaction recipient is not the blockchain operator'
            return result
        if receipt['status'] != 1:
            result['reason'] = 'transaction reverted on-chain'
            return result
        required = int(getattr(settings, 'BLOCKCHAIN_CONFIRMATIONS', 1))
        confirmations = max(0, int(self.w3.eth.block_number) - int(receipt['blockNumber']) + 1)
        if confirmations < required:
            result['reason'] = f'only {confirmations} of {required} required confirmations'
            return result
        result['valid'] = True
        return result

    def owner_of(self, token_id):
        self._require_connection()
        data = self.contract.functions.getProduct(int(token_id)).call()
        return data[4] if data and data[6] else None

    def verify(self):
        return {
            'valid': self.is_connected() and self.contract_code_exists(),
            'checked': 0,
            'broken_at': None,
            'reason': '' if self.is_connected() else 'Node not reachable',
        }

    def verify_token(self, token_id):
        try:
            valid, creator, owner = self.contract.functions.verifyProduct(int(token_id)).call()
            return {'valid': bool(valid), 'reason': '', 'owner': owner}
        except Exception as exc:
            return {'valid': False, 'reason': str(exc)[:200]}
