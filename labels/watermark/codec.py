"""Payload layer: numeric code <-> protected bit string.

Version 2 (current, used for every new label):

    version  1 byte    format marker (must equal 2)
    code     5 bytes   12-digit item code
    product  2 bytes   truncated SHA-256 of the item code (binds the label to the piece)
    day      2 bytes   issue day, days since 2020-01-01
    tag      2 bytes   truncated HMAC-SHA256 over the ten bytes above (authenticity key)
             -- Reed-Solomon parity (NSYM_V2 bytes) --

The tag replaces the CRC of version 1: it proves the ten-byte payload was
produced with the TraceCraft secret and rejects random decodes.

Version 1 (legacy labels printed before the upgrade):

    code 5 bytes + CRC 2 bytes + Reed-Solomon 8 bytes, no metadata.

The decoder tries version 2 first and falls back to version 1, so labels that
were already printed keep working. The all-zero code is reserved: the decoder
returns it for images that carry no hidden code, so real labels never use it.
"""

import hashlib
import hmac
from dataclasses import dataclass
from datetime import date, timedelta

import numpy as np
from reedsolo import ReedSolomonError, RSCodec

CODE_DIGITS = 12
DATA_BYTES = 5  # 10**12 < 2**40
CRC_BYTES = 2
ZERO_CODE = '0' * CODE_DIGITS

# --- version 2 ---------------------------------------------------------------
V2_DATA_BYTES = 1 + DATA_BYTES + 2 + 2 + 2  # version, code, product hash, day, tag
V2_HASH_BYTES = 2
V2_TAG_BYTES = 2
V2_NSYM = 8  # RS parity bytes -> corrects 4 byte errors or 8 erasures
V2_TOTAL_BYTES = V2_DATA_BYTES + V2_NSYM  # 20 bytes -> 160 bits
V2_VERSION = 2

# --- version 1 (legacy) ------------------------------------------------------
V1_NSYM = 8
V1_TOTAL_BYTES = DATA_BYTES + CRC_BYTES + V1_NSYM  # 15 bytes -> 120 bits

EPOCH = date(2020, 1, 1)
MAX_DAY = 0xFFFF


def total_bytes(version=2):
    return V2_TOTAL_BYTES if version == 2 else V1_TOTAL_BYTES


def total_bits(version=2):
    return total_bytes(version) * 8


def crc16(data: bytes) -> int:
    crc = 0xFFFF
    for b in data:
        crc ^= b << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) if crc & 0x8000 else (crc << 1)
            crc &= 0xFFFF
    return crc


def key_rng(key: str, purpose: str):
    seed = int.from_bytes(hashlib.sha256(f'{purpose}|{key}'.encode()).digest()[:8], 'big')
    return np.random.default_rng(seed)


def scramble_bits(key: str, n: int):
    return key_rng(key, 'scramble').integers(0, 2, n).astype(np.uint8)


def validate_code(code: str) -> str:
    code = str(code).strip()
    if len(code) != CODE_DIGITS or not code.isdigit():
        raise ValueError(f'Code must be exactly {CODE_DIGITS} digits.')
    if code == ZERO_CODE:
        raise ValueError('The all-zero code is reserved.')
    return code


def hash_product(product_code: str) -> bytes:
    """Short product binding stored in the label (2 bytes)."""
    if not product_code:
        return b'\x00\x00'
    return hashlib.sha256(f'product|{product_code}'.encode()).digest()[:V2_HASH_BYTES]


def day_number(day: date | None = None) -> int:
    day = day or date.today()
    return min(max((day - EPOCH).days, 0), MAX_DAY)


def day_date(number: int) -> date | None:
    return EPOCH + timedelta(days=int(number)) if number else None


def _tag(key: str, body: bytes) -> bytes:
    return hmac.new(key.encode(), b'v2|' + body, hashlib.sha256).digest()[:V2_TAG_BYTES]


def encode_payload(code: str, key: str, product_code='', issue_day=None, version=2) -> np.ndarray:
    """Return the scrambled/padded bit string for a code (version 2 by default)."""
    code = validate_code(code)
    value = int(code)
    if version == 1:  # legacy format, kept for tests and re-encoding old labels
        data = value.to_bytes(DATA_BYTES, 'big')
        data += crc16(data).to_bytes(CRC_BYTES, 'big')
        coded = bytes(RSCodec(V1_NSYM).encode(data))
        n = V1_TOTAL_BYTES * 8
    else:
        day = day_number(date.fromisoformat(issue_day) if isinstance(issue_day, str) else issue_day)
        body = bytes([V2_VERSION]) + value.to_bytes(DATA_BYTES, 'big') + hash_product(product_code)
        body += int(day).to_bytes(2, 'big')
        body += _tag(key, body)
        coded = bytes(RSCodec(V2_NSYM).encode(body))
        n = V2_TOTAL_BYTES * 8
    bits = np.unpackbits(np.frombuffer(coded, np.uint8))
    return bits ^ scramble_bits(key, n)


@dataclass
class PayloadResult:
    ok: bool
    code: str = ''
    corrected: int = 0  # bytes repaired by Reed-Solomon
    erasures: int = 0
    reason: str = ''
    version: int = 0
    product_hash: bytes = b''
    issue_day: int = 0
    bits: object = None  # the recovered 0/1 bit array (for the damage map)

    @property
    def issue_date(self):
        return day_date(self.issue_day) if self.version == 2 else None


def _soft_to_hard(soft, key, n):
    scr = scramble_bits(key, n)
    soft = np.where(scr == 1, -soft, soft)  # undo scrambling on the soft values
    return soft, (soft > 0).astype(np.uint8)


def _rs_decode(soft, key, nsym, total_bytes_, authenticate):
    """Try escalating erasure lists until a candidate also passes HMAC/CRC validation."""
    n = total_bytes_ * 8
    soft, hard = _soft_to_hard(soft, key, n)
    coded = np.packbits(hard).tobytes()
    # reliability of each byte = its weakest bit
    byte_rel = np.abs(soft).reshape(-1, 8).min(axis=1)
    order = list(np.argsort(byte_rel))  # least reliable first
    rsc = RSCodec(nsym)
    reason = 'error correction failed'
    for k in range(0, nsym + 1):
        erase = sorted(int(i) for i in order[:k])
        try:
            msg, _, errata = rsc.decode(coded, erase_pos=erase or None)
        except ReedSolomonError:
            continue
        valid, reason = authenticate(bytes(msg))
        if valid:
            return bytes(msg), len(errata), k, ''
        # RS success alone is not enough: a miscorrected candidate must not stop the search.
    return None, 0, 0, reason


def _decode_v2(soft, key) -> PayloadResult:
    def authenticate(msg):
        if len(msg) < V2_DATA_BYTES:
            return False, 'incomplete payload'
        body = msg[:V2_DATA_BYTES]
        if body[0] != V2_VERSION:
            return False, 'unsupported payload version'
        value = int.from_bytes(body[1 : 1 + DATA_BYTES], 'big')
        if value == 0 or value >= 10**CODE_DIGITS:
            return False, 'code out of range'
        if not hmac.compare_digest(body[10:12], _tag(key, body[:10])):
            return False, 'signature mismatch'
        return True, ''

    msg, corrected, k, reason = _rs_decode(soft, key, V2_NSYM, V2_TOTAL_BYTES, authenticate)
    if msg is None:
        return PayloadResult(False, reason=reason)
    body = msg[:V2_DATA_BYTES]
    value = int.from_bytes(body[1 : 1 + DATA_BYTES], 'big')
    product, day = body[6:8], int.from_bytes(body[8:10], 'big')
    _, hard = _soft_to_hard(soft, key, V2_TOTAL_BYTES * 8)
    return PayloadResult(
        True, str(value).zfill(CODE_DIGITS), corrected=corrected, erasures=k,
        version=2, product_hash=product, issue_day=day, bits=hard,
    )  # fmt: skip


def _decode_v1(soft, key) -> PayloadResult:
    def authenticate(msg):
        if len(msg) < DATA_BYTES + CRC_BYTES:
            return False, 'incomplete payload'
        data = msg[:DATA_BYTES]
        crc = int.from_bytes(msg[DATA_BYTES : DATA_BYTES + CRC_BYTES], 'big')
        if crc16(data) != crc:
            return False, 'checksum failed'
        value = int.from_bytes(data, 'big')
        if value == 0 or value >= 10**CODE_DIGITS:
            return False, 'code out of range'
        return True, ''

    msg, corrected, k, reason = _rs_decode(soft, key, V1_NSYM, V1_TOTAL_BYTES, authenticate)
    if msg is None:
        return PayloadResult(False, reason=reason)
    data = msg[:DATA_BYTES]
    value = int.from_bytes(data, 'big')
    _, hard = _soft_to_hard(soft, key, V1_TOTAL_BYTES * 8)
    return PayloadResult(True, str(value).zfill(CODE_DIGITS), corrected=corrected, erasures=k, version=1, bits=hard)


def decode_payload(soft_bits: np.ndarray, key: str) -> PayloadResult:
    """soft_bits: one reliability value per coded bit, >0 means bit 1.

    The format is recognised from the length: 160 values = version 2, 120 = version 1.
    """
    soft = np.asarray(soft_bits, np.float32).ravel()
    if soft.size == total_bits(2):
        return _decode_v2(soft, key)
    if soft.size == total_bits(1):
        return _decode_v1(soft, key)
    raise ValueError(f'Expected {total_bits(2)} (v2) or {total_bits(1)} (v1) soft bits, got {soft.size}.')
