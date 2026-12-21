"""Hash and check passwords. Plain passwords are never stored.

How it works, in short:
  * A password is turned into a hash by a deliberately slow one-way
    function (scrypt). You cannot run it backwards to get the password.
  * A random "salt" is mixed in, so two users with the same password get
    different hashes, and ready-made tables of common hashes are useless.
  * To log in, we hash the typed password with the SAME salt and settings
    and compare the result with the stored hash.
"""
import hashlib
import hmac
import secrets

# scrypt cost settings. Higher numbers = slower for an attacker, but also for
# us. These are stored inside every hash, so they can be raised later without
# breaking passwords that were hashed with older settings.
SCRYPT_N = 2 ** 14
SCRYPT_R = 8
SCRYPT_P = 1
SALT_BYTES = 16
SCHEME = "scrypt"

MIN_PASSWORD_LENGTH = 8
MAX_PASSWORD_LENGTH = 128   # stops absurdly long input from hogging the CPU


def hash_password(password):
    """Return a self-describing text hash: scheme$n$r$p$salt$digest."""
    salt = secrets.token_bytes(SALT_BYTES)
    digest = hashlib.scrypt(password.encode("utf-8"), salt=salt,
                            n=SCRYPT_N, r=SCRYPT_R, p=SCRYPT_P)
    return (f"{SCHEME}${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}$"
            f"{salt.hex()}${digest.hex()}")


def verify_password(password, stored_hash):
    """True if `password` matches `stored_hash`. Never raises on bad input."""
    try:
        scheme, n, r, p, salt_hex, digest_hex = stored_hash.split("$")
        if scheme != SCHEME:
            return False
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(digest_hex)
        candidate = hashlib.scrypt(password.encode("utf-8"), salt=salt,
                                   n=int(n), r=int(r), p=int(p),
                                   dklen=len(expected))
    except (ValueError, AttributeError, TypeError):
        return False    # a damaged or foreign hash simply does not match
    # compare_digest takes the same time however many characters match, so
    # an attacker cannot learn the hash by timing the comparison.
    return hmac.compare_digest(candidate, expected)
