"""Payload layer: numeric code <-> protected bit string.

    12-digit code -> 40-bit integer -> 5 bytes
    + CRC-16/CCITT (2 bytes)        -> 7 bytes   (detects wrong / random decodes)
    + Reed-Solomon parity (NSYM)    -> 7+NSYM bytes (repairs damaged bytes)
    -> bits, XOR-scrambled with a keyed pseudo-random sequence

The all-zero code is reserved: the decoder returns it for images that carry no
hidden code, so real labels never use it.
"""

import hashlib
from dataclasses import dataclass

import numpy as np
from reedsolo import ReedSolomonError, RSCodec

CODE_DIGITS = 12
DATA_BYTES = 5  # 10**12 < 2**40
CRC_BYTES = 2
NSYM = 8  # RS parity bytes -> corrects 4 byte errors or 8 erasures
ZERO_CODE = '0' * CODE_DIGITS


def total_bytes(nsym=NSYM):
    return DATA_BYTES + CRC_BYTES + nsym


def total_bits(nsym=NSYM):
    return total_bytes(nsym) * 8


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


def encode_payload(code: str, key: str, nsym=NSYM) -> np.ndarray:
    code = validate_code(code)
    data = int(code).to_bytes(DATA_BYTES, 'big')
    data += crc16(data).to_bytes(CRC_BYTES, 'big')
    coded = bytes(RSCodec(nsym).encode(data))
    bits = np.unpackbits(np.frombuffer(coded, np.uint8))
    return bits ^ scramble_bits(key, bits.size)


@dataclass
class PayloadResult:
    ok: bool
    code: str = ''
    corrected: int = 0  # bytes repaired by Reed-Solomon
    erasures: int = 0
    reason: str = ''


def decode_payload(soft_bits: np.ndarray, key: str, nsym=NSYM) -> PayloadResult:
    """soft_bits: one reliability value per coded bit, >0 means bit 1."""
    n = total_bits(nsym)
    scr = scramble_bits(key, n)
    soft = np.where(scr == 1, -soft_bits, soft_bits)  # undo scrambling on the soft values
    hard = (soft > 0).astype(np.uint8)
    coded = np.packbits(hard).tobytes()
    # reliability of each byte = its weakest bit
    byte_rel = np.abs(soft).reshape(-1, 8).min(axis=1)
    order = list(np.argsort(byte_rel))  # least reliable first
    rsc = RSCodec(nsym)
    for k in range(0, nsym + 1):
        erase = sorted(int(i) for i in order[:k])
        try:
            msg, _, errata = rsc.decode(coded, erase_pos=erase or None)
        except ReedSolomonError:
            continue
        msg = bytes(msg)
        data, crc = msg[:DATA_BYTES], int.from_bytes(msg[DATA_BYTES : DATA_BYTES + CRC_BYTES], 'big')
        if crc16(data) != crc:
            continue
        value = int.from_bytes(data, 'big')
        if value == 0 or value >= 10**CODE_DIGITS:
            continue
        return PayloadResult(True, str(value).zfill(CODE_DIGITS), corrected=len(errata), erasures=k)
    return PayloadResult(False, reason='error correction / checksum failed')
