"""Mandate Passport: a post-quantum (ML-DSA-65, FIPS 204) signature on every mandate.

EDUCATIONAL IMPLEMENTATION. The signatures come from `dilithium-py`, a pure-Python
reference implementation whose own README says it must not be used for real
cryptography (not constant-time, not audited). A production gateway would use
liboqs (or an HSM) for ML-DSA. The surrounding design (sign at creation, verify
before every payment, fail closed) is what this module demonstrates.

The key pair is generated in memory when the app starts and is never persisted,
logged or returned. Only the public key and signatures leave this module.
"""
from __future__ import annotations

import hashlib
import json
import time
from dataclasses import dataclass

from dilithium_py.ml_dsa import ML_DSA_65

from shared.contracts import Mandate

ALGORITHM = "ML-DSA-65"


def canonical_mandate_bytes(mandate: Mandate) -> bytes:
    """The exact bytes that are signed: sorted-key compact JSON of the mandate."""
    return json.dumps(
        mandate.model_dump(mode="json"), sort_keys=True, separators=(",", ":")
    ).encode("utf-8")


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@dataclass(frozen=True)
class PassportRecord:
    """Stored next to a mandate: its signature and the hash that was signed."""

    signature: bytes
    sha256: str
    sign_ms: float


@dataclass(frozen=True)
class VerifyResult:
    valid: bool
    ran_ml_dsa: bool  # False when the fast path (hash equals the signed hash) was used
    verify_ms: float


class MandatePassport:
    """Signs mandates and checks them before every payment. Fails closed."""

    algorithm = ALGORITHM

    def __init__(self) -> None:
        self._public_key, self.__secret_key = ML_DSA_65.keygen()

    @property
    def public_key(self) -> bytes:
        return self._public_key

    def sign(self, mandate: Mandate) -> PassportRecord:
        data = canonical_mandate_bytes(mandate)
        started = time.perf_counter()
        signature = ML_DSA_65.sign(self.__secret_key, data)
        sign_ms = (time.perf_counter() - started) * 1000
        if not ML_DSA_65.verify(self._public_key, data, signature):
            raise RuntimeError("Fresh mandate signature failed to verify")
        return PassportRecord(signature=signature, sha256=sha256_hex(data), sign_ms=sign_ms)

    def verify_bytes(self, data: bytes, signature: bytes) -> VerifyResult:
        """Full ML-DSA-65 verification of arbitrary bytes. Any error is a failure."""
        started = time.perf_counter()
        try:
            ok = bool(ML_DSA_65.verify(self._public_key, data, signature))
        except Exception:
            ok = False
        return VerifyResult(
            valid=ok, ran_ml_dsa=True, verify_ms=(time.perf_counter() - started) * 1000
        )

    def check(self, mandate: Mandate | None, record: PassportRecord | None) -> VerifyResult:
        """Is the stored mandate exactly what was signed?

        Fast path: if its canonical SHA-256 equals the hash that was signed (and
        verified) at creation, it is unchanged. Otherwise run ML-DSA-65 verify,
        which fails for any change. Missing mandate or record fails closed.
        """
        if mandate is None or record is None:
            return VerifyResult(valid=False, ran_ml_dsa=False, verify_ms=0.0)
        try:
            data = canonical_mandate_bytes(mandate)
        except Exception:
            return VerifyResult(valid=False, ran_ml_dsa=False, verify_ms=0.0)
        if sha256_hex(data) == record.sha256:
            return VerifyResult(valid=True, ran_ml_dsa=False, verify_ms=0.0)
        return self.verify_bytes(data, record.signature)

    def self_test(self) -> dict:
        started = time.perf_counter()
        try:
            message = b"Dwarapala health self-test"
            signature = ML_DSA_65.sign(self.__secret_key, message)
            valid = self.verify_bytes(message, signature).valid
            rejects_tamper = not self.verify_bytes(message + b"!", signature).valid
            return {"ok": valid and rejects_tamper, "elapsed_ms": round((time.perf_counter() - started) * 1000, 2)}
        except Exception:
            return {"ok": False, "elapsed_ms": round((time.perf_counter() - started) * 1000, 2)}
