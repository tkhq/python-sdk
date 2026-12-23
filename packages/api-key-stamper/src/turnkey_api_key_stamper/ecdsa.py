from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec


def generate_p256() -> tuple[str, str]:
    key = ec.generate_private_key(ec.SECP256R1())
    private_key = f"{key.private_numbers().private_value:064x}"
    public_key = key.public_key().public_bytes(
        encoding=serialization.Encoding.X962,
        format=serialization.PublicFormat.CompressedPoint,
    )
    return private_key, public_key.hex()


def p256_public_key(private_key: str) -> str:
    ec_private_key = ec.derive_private_key(int(private_key, 16), ec.SECP256R1())
    public_key = ec_private_key.public_key().public_bytes(
        encoding=serialization.Encoding.X962,
        format=serialization.PublicFormat.CompressedPoint,
    )
    return public_key.hex()


def sign_p256(private_key: str, content: str) -> str:
    ec_private_key = ec.derive_private_key(int(private_key, 16), ec.SECP256R1())
    signature = ec_private_key.sign(content.encode(), ec.ECDSA(hashes.SHA256()))
    return signature.hex()
