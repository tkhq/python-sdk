import json
from base64 import urlsafe_b64encode
from dataclasses import dataclass
from enum import Enum
from typing import Optional

from .ecdsa import generate_p256, p256_public_key, sign_p256
from .mldsa import generate_ml_dsa, is_ml_dsa, ml_dsa_public_key, sign_ml_dsa


class ApiKeyAlgorithm(str, Enum):
    """Signature algorithm of a Turnkey API key.

    The value is the ``API_KEY_CURVE_*`` name the API expects when the key is registered.
    ``scheme`` is the ``SIGNATURE_SCHEME_*`` name written into ``X-Stamp``.
    """

    P256 = "API_KEY_CURVE_P256"
    ML_DSA_44 = "API_KEY_CURVE_ML_DSA_44"

    @property
    def scheme(self) -> str:
        return _SCHEMES[self]


_SCHEMES = {
    ApiKeyAlgorithm.P256: "SIGNATURE_SCHEME_TK_API_P256",
    ApiKeyAlgorithm.ML_DSA_44: "SIGNATURE_SCHEME_TK_API_ML_DSA_44",
}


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
            private_key, public_key = generate_p256()
        elif is_ml_dsa(parsed.value):
            private_key, public_key = generate_ml_dsa(parsed.value)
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
            derived = p256_public_key(private_key)
            stamp_public_key = derived
        elif is_ml_dsa(parsed.value):
            derived, stamp_public_key = ml_dsa_public_key(parsed.value, private_key)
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
            signature = sign_p256(self.private_key, content)
        elif is_ml_dsa(self.algorithm.value):
            signature = _b64url(
                sign_ml_dsa(self.algorithm.value, self.private_key, content)
            )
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
