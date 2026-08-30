"""Unit tests for scripts/dev/generate_oauth_token.py: PKCE generation.

The script is not a package module, so it is loaded from its file path.
Only the pure cryptographic helper is unit-tested; the browser/HTTP flow
is exercised manually via the dev workflow.
"""

import base64
import hashlib
import importlib.util
import string
from pathlib import Path
from types import ModuleType

_SCRIPT_PATH: Path = (
    Path(__file__).resolve().parent.parent / "scripts" / "dev" / "generate_oauth_token.py"
)

# Characters the PKCE spec allows in a code verifier.
_PKCE_ALLOWED_CHARACTERS: set[str] = set(string.ascii_letters + string.digits + "-._~")


def _load_script_module() -> ModuleType:
    """Load the OAuth script as a module from its file path."""
    spec = importlib.util.spec_from_file_location("generate_oauth_token", _SCRIPT_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_oauth_script = _load_script_module()


class TestGeneratePkcePair:
    def test_verifier_has_spec_compliant_length_and_charset(self) -> None:
        code_verifier, _code_challenge = _oauth_script.generate_pkce_pair()

        # The spec allows 43 to 128 characters; the script uses a fixed length.
        assert 43 <= len(code_verifier) <= 128
        assert set(code_verifier) <= _PKCE_ALLOWED_CHARACTERS

    def test_challenge_is_unpadded_base64url_sha256_of_verifier(self) -> None:
        code_verifier, code_challenge = _oauth_script.generate_pkce_pair()

        expected_hash = hashlib.sha256(code_verifier.encode()).digest()
        expected_challenge = base64.urlsafe_b64encode(expected_hash).decode().rstrip("=")

        assert code_challenge == expected_challenge
        assert "=" not in code_challenge

    def test_each_pair_is_unique(self) -> None:
        first_verifier, _ = _oauth_script.generate_pkce_pair()
        second_verifier, _ = _oauth_script.generate_pkce_pair()

        assert first_verifier != second_verifier
