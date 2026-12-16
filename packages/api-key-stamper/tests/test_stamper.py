import hashlib
import json
from base64 import urlsafe_b64decode

import pytest
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.mldsa import (
    MLDSA44PrivateKey,
    MLDSA44PublicKey,
)

from turnkey_api_key_stamper import (
    ApiKeyAlgorithm,
    ApiKeyStamper,
    ApiKeyStamperConfig,
)
from turnkey_api_key_stamper.stamper import TurnkeyApiKey


def _decode_stamp(stamp_header_value: str) -> dict:
    padded = stamp_header_value + "=" * (-len(stamp_header_value) % 4)
    return json.loads(urlsafe_b64decode(padded))


def _ml_dsa_key_id(public_key_hex: str) -> str:
    return hashlib.sha256(bytes.fromhex(public_key_hex)).hexdigest()


def test_p256_stamp_uses_the_compressed_public_key():
    key = TurnkeyApiKey.generate(ApiKeyAlgorithm.P256)
    stamper = ApiKeyStamper(
        ApiKeyStamperConfig(
            api_public_key=key.public_key,
            api_private_key=key.private_key,
        )
    )

    stamp = stamper.stamp('{"hello":"world"}')
    decoded = _decode_stamp(stamp.stamp_header_value)

    assert stamp.stamp_header_name == "X-Stamp"
    assert decoded["scheme"] == "SIGNATURE_SCHEME_TK_API_P256"
    assert decoded["publicKey"] == key.public_key
    assert decoded["signature"]


def test_ml_dsa_44_stamps_verify_and_differ_for_the_same_body():
    key = TurnkeyApiKey.generate(ApiKeyAlgorithm.ML_DSA_44)
    body = "hello from TKHQ!"
    public_key = MLDSA44PublicKey.from_public_bytes(bytes.fromhex(key.public_key))

    stamps = [key.stamp(body), key.stamp(body)]
    signatures = []
    for stamp in stamps:
        assert stamp.stamp_header_name == "X-Stamp"
        decoded = _decode_stamp(stamp.stamp_header_value)
        assert decoded["scheme"] == "SIGNATURE_SCHEME_TK_API_ML_DSA_44"
        assert decoded["publicKey"] == _ml_dsa_key_id(key.public_key)
        padded = decoded["signature"] + "=" * (-len(decoded["signature"]) % 4)
        signature = urlsafe_b64decode(padded)
        assert len(signature) == 2420
        public_key.verify(signature, body.encode())
        signatures.append(signature)

    assert signatures[0] != signatures[1]


def test_ml_dsa_44_stamper_accepts_the_algorithm_name():
    key = TurnkeyApiKey.generate("API_KEY_CURVE_ML_DSA_44")
    stamper = ApiKeyStamper(
        ApiKeyStamperConfig(
            api_public_key=key.public_key,
            api_private_key=key.private_key,
            algorithm="API_KEY_CURVE_ML_DSA_44",
        )
    )

    decoded = _decode_stamp(stamper.stamp("hello").stamp_header_value)
    assert decoded["publicKey"] == _ml_dsa_key_id(key.public_key)
    assert decoded["scheme"] == "SIGNATURE_SCHEME_TK_API_ML_DSA_44"


def test_assigning_a_new_key_stamps_with_that_key():
    first = TurnkeyApiKey.generate(ApiKeyAlgorithm.ML_DSA_44)
    second = TurnkeyApiKey.generate(ApiKeyAlgorithm.ML_DSA_44)
    stamper = ApiKeyStamper(
        ApiKeyStamperConfig(
            api_public_key=first.public_key,
            api_private_key=first.private_key,
            algorithm=ApiKeyAlgorithm.ML_DSA_44,
        )
    )

    stamper.api_public_key = second.public_key
    stamper.api_private_key = second.private_key

    decoded = _decode_stamp(stamper.stamp("hello").stamp_header_value)
    assert decoded["publicKey"] == _ml_dsa_key_id(second.public_key)
    assert decoded["publicKey"] != _ml_dsa_key_id(first.public_key)


def test_ml_dsa_44_rejects_a_mismatched_public_key():
    key = TurnkeyApiKey.generate(ApiKeyAlgorithm.ML_DSA_44)
    other = TurnkeyApiKey.generate(ApiKeyAlgorithm.ML_DSA_44)

    with pytest.raises(ValueError, match="Bad API key"):
        TurnkeyApiKey.from_strings(
            ApiKeyAlgorithm.ML_DSA_44, key.private_key, other.public_key
        )


def test_ml_dsa_44_rejects_a_wrong_length_private_key():
    with pytest.raises(ValueError, match="31 bytes"):
        TurnkeyApiKey.from_strings(ApiKeyAlgorithm.ML_DSA_44, "ab" * 31)


def test_registered_public_key_round_trips_through_the_seed():
    key = TurnkeyApiKey.generate(ApiKeyAlgorithm.ML_DSA_44)
    loaded = MLDSA44PrivateKey.from_seed_bytes(bytes.fromhex(key.private_key))

    assert loaded.public_key().public_bytes_raw() == bytes.fromhex(key.public_key)


def test_unsupported_algorithm_is_rejected():
    with pytest.raises(ValueError, match="Unsupported API key algorithm"):
        TurnkeyApiKey.generate("API_KEY_CURVE_SECP256K1")


def test_ml_dsa_44_rejects_a_bad_signature():
    key = TurnkeyApiKey.generate(ApiKeyAlgorithm.ML_DSA_44)
    public_key = MLDSA44PublicKey.from_public_bytes(bytes.fromhex(key.public_key))
    decoded = _decode_stamp(key.stamp("hello").stamp_header_value)
    padded = decoded["signature"] + "=" * (-len(decoded["signature"]) % 4)
    signature = bytearray(urlsafe_b64decode(padded))
    signature[0] ^= 0xFF

    with pytest.raises(InvalidSignature):
        public_key.verify(bytes(signature), b"hello")
