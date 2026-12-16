"""High-level blockchain operations used by the rest of the project.

Callers never talk to a backend directly. Every function here is safe to call
from a request: failures are stored on the ChainToken / ChainTransfer row
(status='failed', last_error=...) instead of raising, so a sale never breaks
because a node is down. Failed or pending work is retried with `sync_product`
/ `sync_all` (admin panel buttons or `manage.py chain sync`).
"""

import logging

from django.conf import settings
from django.db import IntegrityError, transaction
from django.urls import reverse
from django.utils import timezone

from blockchain.models import (
    NETWORK_ETHEREUM,
    NETWORK_LOCAL,
    ChainConfig,
    ChainToken,
    ChainTransfer,
    Wallet,
)
from blockchain.wallets import encrypt_private_key, generate_wallet

logger = logging.getLogger(__name__)


# --- configuration -----------------------------------------------------------
def get_config():
    return ChainConfig.load()


def get_backend(config=None):
    config = config or get_config()
    if config.mode == NETWORK_ETHEREUM:
        from blockchain.backends.ethereum import EthereumBackend

        return EthereumBackend(config)
    from blockchain.backends.local import LocalLedgerBackend

    return LocalLedgerBackend()


def status():
    config = get_config()
    info = {
        'mode': config.mode,
        'mode_label': config.get_mode_display(),
        'enabled': config.enabled,
        'auto_mint': config.auto_mint,
        'rpc_url': config.rpc_url,
    }
    try:
        info.update(get_backend(config).status())
    except Exception as exc:
        info.update(
            {
                'connected': False,
                'block_number': 0,
                'contract_ready': False,
                'contract_address': config.contract_address,
                'detail': str(exc),
            }
        )
    network = config.mode
    info['minted'] = ChainToken.objects.filter(network=network, status=ChainToken.STATUS_MINTED).count()
    info['failed_mints'] = ChainToken.objects.filter(network=network).exclude(status=ChainToken.STATUS_MINTED).count()
    info['transfers'] = ChainTransfer.objects.filter(
        token__network=network, status=ChainTransfer.STATUS_CONFIRMED
    ).count()
    info['failed_transfers'] = (
        ChainTransfer.objects.filter(token__network=network).exclude(status=ChainTransfer.STATUS_CONFIRMED).count()
    )
    info['wallets'] = Wallet.objects.count()
    info['unminted_products'] = unminted_products().count()
    return info


def set_mode(mode):
    if mode not in (NETWORK_LOCAL, NETWORK_ETHEREUM):
        raise ValueError('Unknown blockchain mode')
    config = get_config()
    config.mode = mode
    config.save(update_fields=['mode', 'updated_at'])
    return config


def deploy_contract():
    """Deploy ProductRegistry to the Ethereum node. Old Ethereum tokens are reset
    (they belong to the previous contract) so they get re-minted by sync."""
    config = get_config()
    from blockchain.backends.ethereum import EthereumBackend

    result = EthereumBackend(config).deploy()
    with transaction.atomic():
        config.contract_address = result['contract_address']
        config.deployer_address = result['deployer']
        config.deployed_at = timezone.now()
        config.save()
        ChainToken.objects.filter(network=NETWORK_ETHEREUM).exclude(
            contract_address=result['contract_address']
        ).delete()
    return result


# --- wallets -------------------------------------------------------------------
def ensure_wallet(user):
    wallet = Wallet.objects.filter(user=user).first()
    if wallet:
        return wallet
    data = generate_wallet()
    try:
        return Wallet.objects.create(
            user=user, address=data['address'], private_key_encrypted=encrypt_private_key(data['private_key'])
        )
    except IntegrityError:
        return Wallet.objects.get(user=user)


def setup_all_wallets():
    from customauth.models import User

    created = 0
    for user in User.objects.filter(wallet__isnull=True):
        ensure_wallet(user)
        created += 1
    return created


# --- tokens ------------------------------------------------------------------
def metadata_uri(product):
    return settings.SITE_URL.rstrip('/') + reverse('main:trace', args=[product.unique_code])


def current_token(product, network=None):
    network = network or get_config().mode
    return ChainToken.objects.filter(product=product, network=network).first()


def unminted_products():
    from marketplace.models import Product

    network = get_config().mode
    minted_ids = ChainToken.objects.filter(network=network, status=ChainToken.STATUS_MINTED).values_list(
        'product_id', flat=True
    )
    return Product.objects.filter(is_approved=True).exclude(id__in=minted_ids)


def mint_product(product, config=None):
    """Mint the product on the active network. Returns the ChainToken (maybe failed) or None if disabled."""
    config = config or get_config()
    if not config.enabled:
        return None
    try:
        token, _ = ChainToken.objects.get_or_create(product=product, network=config.mode)
    except IntegrityError:
        token = ChainToken.objects.get(product=product, network=config.mode)
    creator_wallet = ensure_wallet(product.creator)
    with transaction.atomic():
        token = ChainToken.objects.select_for_update().get(pk=token.pk)
        if token.is_minted:
            return token
        token.attempts += 1
        token.metadata_uri = metadata_uri(product)
        token.creator_address = creator_wallet.address
        token.status = ChainToken.STATUS_PENDING
        token.last_error = ''
        token.save()
    try:
        result = get_backend(config).mint(product.unique_code, token.metadata_uri, creator_wallet.address)
    except Exception as exc:
        ChainToken.objects.filter(pk=token.pk).exclude(status=ChainToken.STATUS_MINTED).update(
            status=ChainToken.STATUS_FAILED, last_error=str(exc)[:1000]
        )
        token.refresh_from_db()
        logger.warning('Mint failed for %s: %s', product.unique_code, exc)
        return token
    token.token_id = result['token_id']
    token.transaction_hash = result.get('transaction_hash', '')
    token.block_number = result.get('block_number')
    token.contract_address = config.contract_address if config.mode == NETWORK_ETHEREUM else ''
    token.current_owner_address = creator_wallet.address
    token.status = ChainToken.STATUS_MINTED
    token.minted_at = timezone.now()
    token.last_error = ''
    token.save()
    logger.info('Minted %s as token %s on %s', product.unique_code, token.token_id, config.mode)
    return token


def _record_transfer(token, ownership_transfer, backend):
    record = ChainTransfer.objects.filter(token=token, ownership_transfer=ownership_transfer).first()
    if record and record.status == ChainTransfer.STATUS_CONFIRMED:
        return record
    from_wallet = ensure_wallet(ownership_transfer.from_user)
    to_wallet = ensure_wallet(ownership_transfer.to_user)
    try:
        with transaction.atomic():
            record = ChainTransfer.objects.select_for_update().filter(
                token=token, ownership_transfer=ownership_transfer
            ).first()
            if record is None:
                record = ChainTransfer(token=token, ownership_transfer=ownership_transfer)
            if record.status == ChainTransfer.STATUS_CONFIRMED:
                return record
            record.from_address = from_wallet.address
            record.to_address = to_wallet.address
            record.price = ownership_transfer.sale_price
            record.attempts += 1
            record.status = ChainTransfer.STATUS_PENDING
            record.last_error = ''
            record.save()
    except IntegrityError:
        return _record_transfer(token, ownership_transfer, backend)
    try:
        result = backend.transfer(
            token.token_id,
            from_wallet.address,
            to_wallet.address,
            ownership_transfer.sale_price,
            operation_id=ownership_transfer.pk,
        )
    except Exception as exc:
        ChainTransfer.objects.filter(pk=record.pk).exclude(status=ChainTransfer.STATUS_CONFIRMED).update(
            status=ChainTransfer.STATUS_FAILED, last_error=str(exc)[:1000]
        )
        record.refresh_from_db()
        logger.warning('Chain transfer failed for transfer #%s: %s', ownership_transfer.pk, exc)
        return record
    record.transaction_hash = result.get('transaction_hash', '')
    record.block_number = result.get('block_number')
    record.gas_used = result.get('gas_used')
    record.status = ChainTransfer.STATUS_CONFIRMED
    record.confirmed_at = timezone.now()
    record.last_error = ''
    record.save()
    return record


def sync_product(product):
    """Bring a product's on-chain state in line with the database:
    mint it if needed, then record every completed sale in order.
    Returns (token, list_of_chain_transfers)."""
    config = get_config()
    if not config.enabled or not product.is_approved:
        return None, []
    token = mint_product(product, config)
    if token is None or not token.is_minted:
        return token, []
    backend = get_backend(config)
    records = []
    for ot in product.get_ownership_history():
        record = _record_transfer(token, ot, backend)
        records.append(record)
        if record.status != ChainTransfer.STATUS_CONFIRMED:
            break  # keep order: later transfers depend on this one
    owner = backend.owner_of(token.token_id)
    if owner and token.current_owner_address.lower() != owner.lower():
        token.current_owner_address = owner
        token.save(update_fields=['current_owner_address', 'updated_at'])
    return token, records


def record_sale(ownership_transfer):
    """Called right after a sale is completed."""
    try:
        return sync_product(ownership_transfer.product)
    except Exception as exc:  # never break the sale
        logger.error('record_sale error: %s', exc)
        return None, []


def sync_all():
    """Mint every approved product not yet minted and replay missing transfers."""
    from marketplace.models import Product

    network = get_config().mode
    tokens_q = ChainToken.objects.filter(network=network, status=ChainToken.STATUS_MINTED)
    transfers_q = ChainTransfer.objects.filter(token__network=network, status=ChainTransfer.STATUS_CONFIRMED)
    minted_before, transfers_before = tokens_q.count(), transfers_q.count()
    for product in Product.objects.filter(is_approved=True).order_by('created_at'):
        sync_product(product)
    return {
        'minted': tokens_q.count() - minted_before,
        'transfers': transfers_q.count() - transfers_before,
        'failed': (
            ChainToken.objects.filter(network=network).exclude(status=ChainToken.STATUS_MINTED).count()
            + ChainTransfer.objects.filter(token__network=network)
            .exclude(status=ChainTransfer.STATUS_CONFIRMED)
            .count()
        ),
    }


# --- verification ------------------------------------------------------------
def verify_chain():
    return get_backend().verify()


def verify_product(product):
    """Data for the public trace page."""
    config = get_config()
    token = current_token(product, config.mode)
    result = {
        'network': config.get_mode_display(),
        'mode': config.mode,
        'token': token,
        'minted': bool(token and token.is_minted),
        'valid': False,
        'owner_matches': False,
        'reason': '',
        'transfers': [],
    }
    if not token or not token.is_minted:
        result['reason'] = 'Not yet recorded on the blockchain.'
        return result
    result['transfers'] = list(token.transfers.filter(status=ChainTransfer.STATUS_CONFIRMED).order_by('block_number'))
    try:
        check = get_backend(config).verify_token(token.token_id)
    except Exception as exc:
        check = {'valid': False, 'reason': str(exc)[:200]}
    result['valid'] = check.get('valid', False)
    result['reason'] = check.get('reason', '')
    owner_wallet = Wallet.objects.filter(user=product.current_owner).first()
    on_chain_owner = check.get('owner')
    result['on_chain_owner'] = on_chain_owner
    result['owner_matches'] = bool(
        owner_wallet and on_chain_owner and owner_wallet.address.lower() == on_chain_owner.lower()
    )
    return result


# --- generic anchoring (security labels) -----------------------------------
def anchor_hash(kind, data_hash, meta=None):
    """Write a hash on the active chain. Returns (result_dict, network) or raises."""
    config = get_config()
    if not config.enabled:
        raise RuntimeError('Blockchain is disabled.')
    return get_backend(config).anchor(kind, data_hash, meta), config.mode


def check_anchor(data_hash, network, tx_hash=''):
    """Look up an anchored hash.

    Returns dict(valid=True/False, reason) when found, None when the chain is reachable
    but the record does not exist, and dict(unavailable=True) when the chain can't be reached.
    """
    try:
        if network == NETWORK_ETHEREUM:
            from blockchain.backends.ethereum import EthereumBackend

            return EthereumBackend(get_config()).find_anchor(data_hash, tx_hash)
        from blockchain.backends.local import LocalLedgerBackend

        return LocalLedgerBackend().find_anchor(data_hash)
    except Exception as exc:
        return {'valid': None, 'unavailable': True, 'reason': f'chain unavailable: {exc}'[:200]}
