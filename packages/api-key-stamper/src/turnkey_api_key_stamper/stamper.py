import hashlib
import json
from base64 import urlsafe_b64encode
from dataclasses import dataclass
from enum import Enum
from typing import Optional

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.mldsa import MLDSA44PrivateKey

ML_DSA_SEED_LENGTH = 32


class ApiKeyAlgorithm(str, Enum):
    """Signature algorithm of a Turnkey API key.

    The value is the ``API_KEY_CURVE_*`` name the API expects when the key is registered.
    """

    P256 = "API_KEY_CURVE_P256"
    ML_DSA_44 = "API_KEY_CURVE_ML_DSA_44"

    @property
    def scheme(self) -> str:
        if self is ApiKeyAlgorithm.P256:
            return "SIGNATURE_SCHEME_TK_API_P256"
        if self is ApiKeyAlgorithm.ML_DSA_44:
            return "SIGNATURE_SCHEME_TK_API_ML_DSA_44"
        raise ValueError(f"Unsupported API key algorithm: {self}")


def _parse_algorithm(algorithm: "ApiKeyAlgorithm | str") -> ApiKeyAlgorithm:
    if isinstance(algorithm, ApiKeyAlgorithm):
        return algorithm
    try:
        return ApiKeyAlgorithm(algorithm)
    except ValueError:
        raise ValueError(f"Unsupported API key algorithm: {algorithm}") from None


def _b64url(data: bytes) -> str:
    return urlsafe_b64encode(data).decode().rstrip("=")


def _encode_stamp(public_key: str, scheme: str, signature: str) -> "TStamp":
    payload = {
        "publicKey": public_key,
        "scheme": scheme,
        "signature": signature,
    }
    return TStamp(
        stamp_header_name="X-Stamp",
        stamp_header_value=_b64url(json.dumps(payload).encode()),
    )


@dataclass
class ApiKeyStamperConfig:
    """Configuration for API key stamper."""

    api_public_key: str
    api_private_key: str
    # Defaults to P-256. Pass ApiKeyAlgorithm.ML_DSA_44 for a post-quantum key.
    algorithm: ApiKeyAlgorithm | str = ApiKeyAlgorithm.P256


@dataclass
class TStamp:
    """Stamp result containing header name and value."""

    stamp_header_name: str
    stamp_header_value: str


class TurnkeyApiKey:
    """A Turnkey API key for one algorithm.

    ``public_key`` is the hex key to register. ``private_key`` is the hex
    scalar for P-256, or the 32-byte seed for ML-DSA-44. ``stamp`` puts the
    registered public key in a P-256 stamp, and the SHA-256 of the public key
    in an ML-DSA-44 stamp.
    """

    def __init__(
        self,
        algorithm: ApiKeyAlgorithm,
        private_key: str,
        public_key: str,
        stamp_public_key: str,
    ):
        self.algorithm = algorithm
        self.private_key = private_key
        self.public_key = public_key
        self.stamp_public_key = stamp_public_key

    @classmethod
    def generate(
        cls, algorithm: ApiKeyAlgorithm | str = ApiKeyAlgorithm.P256
    ) -> "TurnkeyApiKey":
        """Generate a new random API key for ``algorithm``."""
        parsed = _parse_algorithm(algorithm)
        if parsed is ApiKeyAlgorithm.P256:
            private_key, public_key = _generate_p256()
        elif parsed is ApiKeyAlgorithm.ML_DSA_44:
            private_key, public_key = _generate_ml_dsa_44()
        else:
            raise ValueError(f"Unsupported API key algorithm: {parsed}")
        return cls.from_strings(parsed, private_key, public_key)

    @classmethod
    def from_strings(
        cls,
        algorithm: ApiKeyAlgorithm | str,
        private_key: str,
        public_key: Optional[str] = None,
    ) -> "TurnkeyApiKey":
        """Load a key from hex strings.

        When ``public_key`` is set, it must match the key derived from
        ``private_key``.
        """
        parsed = _parse_algorithm(algorithm)
        if parsed is ApiKeyAlgorithm.P256:
            derived = _p256_public_key(private_key)
            stamp_public_key = derived
        elif parsed is ApiKeyAlgorithm.ML_DSA_44:
            derived, stamp_public_key = _ml_dsa_44_public_key(private_key)
        else:
            raise ValueError(f"Unsupported API key algorithm: {parsed}")

        if public_key is not None and derived != public_key.lower():
            raise ValueError(
                f"Bad API key. Expected to get public key {public_key}, got {derived}"
            )

        return cls(parsed, private_key.lower(), derived, stamp_public_key)

    def stamp(self, content: str) -> TStamp:
        """Sign ``content`` and return an ``X-Stamp`` header."""
        if self.algorithm is ApiKeyAlgorithm.P256:
            signature = _sign_p256(self.private_key, content)
        elif self.algorithm is ApiKeyAlgorithm.ML_DSA_44:
            signature = _sign_ml_dsa_44(self.private_key, content)
        else:
            raise ValueError(f"Unsupported API key algorithm: {self.algorithm}")

        return _encode_stamp(self.stamp_public_key, self.algorithm.scheme, signature)


class ApiKeyStamper:
    """Stamps requests to the Turnkey API for authentication using API keys."""

    def __init__(self, config: ApiKeyStamperConfig):
        """Initialize the stamper with API key configuration.

        Args:
            config: API key stamper configuration
        """
        # Validate the pair now. stamp reads the attributes again, so a later
        # assignment rotates the key the same way it did before.
        key = TurnkeyApiKey.from_strings(
            config.algorithm, config.api_private_key, config.api_public_key
        )
        self.api_public_key = config.api_public_key
        self.api_private_key = config.api_private_key
        self.algorithm = key.algorithm
        self.stamp_header_name = "X-Stamp"

    def stamp(self, content: str) -> TStamp:
        """Create an authentication stamp for the given content.

        Args:
            content: The request content/payload to stamp (as JSON string)

        Returns:
            TStamp object with header name and base64url-encoded stamp value
        """
        return TurnkeyApiKey.from_strings(
            self.algorithm, self.api_private_key, self.api_public_key
        ).stamp(content)


def _generate_p256() -> tuple[str, str]:
    key = ec.generate_private_key(ec.SECP256R1())
    private_key = f"{key.private_numbers().private_value:064x}"
    public_key = key.public_key().public_bytes(
        encoding=serialization.Encoding.X962,
        format=serialization.PublicFormat.CompressedPoint,
    )
    return private_key, public_key.hex()


def _p256_public_key(private_key: str) -> str:
    ec_private_key = ec.derive_private_key(int(private_key, 16), ec.SECP256R1())
    public_key = ec_private_key.public_key().public_bytes(
        encoding=serialization.Encoding.X962,
        format=serialization.PublicFormat.CompressedPoint,
    )
    return public_key.hex()


def _sign_p256(private_key: str, content: str) -> str:
    ec_private_key = ec.derive_private_key(int(private_key, 16), ec.SECP256R1())
    signature = ec_private_key.sign(content.encode(), ec.ECDSA(hashes.SHA256()))
    return signature.hex()


def _generate_ml_dsa_44() -> tuple[str, str]:
    key = MLDSA44PrivateKey.generate()
    return key.private_bytes_raw().hex(), key.public_key().public_bytes_raw().hex()


def _ml_dsa_44_public_key(private_key: str) -> tuple[str, str]:
    try:
        seed = bytes.fromhex(private_key)
    except ValueError as exc:
        raise ValueError("Bad API key. Private key is not hex") from exc
    if len(seed) != ML_DSA_SEED_LENGTH:
        raise ValueError(
            "Bad API key. Expected a "
            f"{ML_DSA_SEED_LENGTH}-byte {ApiKeyAlgorithm.ML_DSA_44.value} private key, "
            f"got {len(seed)} bytes"
        )

    public_key = MLDSA44PrivateKey.from_seed_bytes(seed).public_key().public_bytes_raw()
    key_id = hashlib.sha256(public_key).hexdigest()
    return public_key.hex(), key_id


def _sign_ml_dsa_44(private_key: str, content: str) -> str:
    seed = bytes.fromhex(private_key)
    # No context. cryptography's sign is hedged, so each stamp differs.
    signature = MLDSA44PrivateKey.from_seed_bytes(seed).sign(content.encode())
    return _b64url(signature)
