"""Ethereum backend using the ProductRegistry Solidity contract via Web3.

Designed for Ganache in development: account[0] is unlocked and acts as the
registry owner, so transactions use transact() without manual signing.
"""

import json
from pathlib import Path

CONTRACT_DIR = Path(__file__).resolve().parent.parent / 'contracts'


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
        tx_hash = fn.transact({'from': self.operator(), 'gas': gas})
        receipt = self.w3.eth.wait_for_transaction_receipt(tx_hash, timeout=60)
        if receipt.status != 1:
            raise RuntimeError('Transaction reverted on-chain.')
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
        receipt = self.w3.eth.wait_for_transaction_receipt(tx_hash, timeout=60)
        return {
            'contract_address': receipt.contractAddress,
            'deployer': operator,
            'transaction_hash': self.w3.to_hex(tx_hash),
            'block_number': receipt.blockNumber,
        }

    def mint(self, product_code, metadata_uri, creator_address):
        creator = self.w3.to_checksum_address(creator_address)
        receipt, result = self._send(self.contract.functions.mintProduct(product_code, metadata_uri, creator))
        events = self.contract.events.ProductMinted().process_receipt(receipt)
        if not events:
            raise RuntimeError('Mint transaction emitted no ProductMinted event.')
        result['token_id'] = int(events[0]['args']['tokenId'])
        return result

    def transfer(self, token_id, from_address, to_address, price):
        on_chain_owner = self.owner_of(token_id)
        if on_chain_owner and on_chain_owner.lower() != from_address.lower():
            raise RuntimeError(f'On-chain owner of token {token_id} is {on_chain_owner}, not {from_address}.')
        to = self.w3.to_checksum_address(to_address)
        _, result = self._send(self.contract.functions.transferOwnership(int(token_id), to, int(round(price))))
        return result

    def anchor(self, kind, data_hash, meta=None):
        """Anchor a hash on-chain as the data of a zero-value transaction to the operator itself."""
        self._require_connection()
        op = self.operator()
        tx_hash = self.w3.eth.send_transaction(
            {'from': op, 'to': op, 'value': 0, 'gas': 60_000, 'data': '0x' + data_hash.removeprefix('0x')}
        )
        receipt = self.w3.eth.wait_for_transaction_receipt(tx_hash, timeout=60)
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
        except TransactionNotFound:
            return None
        data = tx['input'].hex() if hasattr(tx['input'], 'hex') else str(tx['input'])
        valid = data.removeprefix('0x').lower() == data_hash.removeprefix('0x').lower()
        return {
            'transaction_hash': tx_hash,
            'block_number': tx['blockNumber'],
            'valid': valid,
            'reason': '' if valid else 'on-chain data does not match',
        }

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
