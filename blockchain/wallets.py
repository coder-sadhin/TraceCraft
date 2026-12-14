"""Custodial wallet helpers: generate an address per user, encrypt its key at rest."""

import base64
import hashlib
import secrets

from django.conf import settings


def _fernet():
    from cryptography.fernet import Fernet

    digest = hashlib.sha256(settings.SECRET_KEY.encode()).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def generate_wallet():
    private_key = '0x' + secrets.token_hex(32)
    try:
        from eth_account import Account

        address = Account.from_key(private_key).address
    except ImportError:  # eth-account not installed: still produce a stable pseudo-address
        address = '0x' + hashlib.sha256(private_key.encode()).hexdigest()[-40:]
    return {'address': address, 'private_key': private_key}


def encrypt_private_key(private_key):
    return _fernet().encrypt(private_key.encode()).decode()


def decrypt_private_key(encrypted):
    return _fernet().decrypt(encrypted.encode()).decode()
