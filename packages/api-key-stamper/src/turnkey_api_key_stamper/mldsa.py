import hashlib

from cryptography.hazmat.primitives.asymmetric.mldsa import MLDSA44PrivateKey

ML_DSA_SEED_LENGTH = 32

# Another ML-DSA parameter set is one entry here. The key class must accept a
# 32-byte seed and return raw public and signature bytes.
ML_DSA = {
    "API_KEY_CURVE_ML_DSA_44": MLDSA44PrivateKey,
}


def is_ml_dsa(algorithm: str) -> bool:
    return algorithm in ML_DSA


def generate_ml_dsa(algorithm: str) -> tuple[str, str]:
    key = ML_DSA[algorithm].generate()
    return key.private_bytes_raw().hex(), key.public_key().public_bytes_raw().hex()


def ml_dsa_public_key(algorithm: str, private_key: str) -> tuple[str, str]:
    try:
        seed = bytes.fromhex(private_key)
    except ValueError as exc:
        raise ValueError("Bad API key. Private key is not hex") from exc
    if len(seed) != ML_DSA_SEED_LENGTH:
        raise ValueError(
            "Bad API key. Expected a "
            f"{ML_DSA_SEED_LENGTH}-byte {algorithm} private key, "
            f"got {len(seed)} bytes"
        )

    public_key = ML_DSA[algorithm].from_seed_bytes(seed).public_key().public_bytes_raw()
    key_id = hashlib.sha256(public_key).hexdigest()
    return public_key.hex(), key_id


def sign_ml_dsa(algorithm: str, private_key: str, content: str) -> bytes:
    seed = bytes.fromhex(private_key)
    # No context. cryptography's sign is hedged, so each stamp differs.
    return ML_DSA[algorithm].from_seed_bytes(seed).sign(content.encode())
