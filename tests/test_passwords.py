import pytest

from robowatch.passwords import hash_password, verify_password


def test_correct_password_is_accepted():
    stored = hash_password("correct horse")
    assert verify_password("correct horse", stored) is True


def test_wrong_password_is_rejected():
    stored = hash_password("correct horse")
    assert verify_password("wrong horse", stored) is False
    assert verify_password("", stored) is False
    assert verify_password("Correct horse", stored) is False   # case matters


def test_the_password_is_not_visible_in_the_hash():
    stored = hash_password("correct horse")
    assert "correct" not in stored
    assert "horse" not in stored


def test_same_password_gives_different_hashes_because_of_the_salt():
    first = hash_password("correct horse")
    second = hash_password("correct horse")
    assert first != second
    assert verify_password("correct horse", first)
    assert verify_password("correct horse", second)


def test_hash_describes_its_own_settings():
    scheme, n, r, p, salt, digest = hash_password("x").split("$")
    assert scheme == "scrypt"
    assert (int(n), int(r), int(p)) == (2 ** 14, 8, 1)
    assert len(bytes.fromhex(salt)) == 16
    assert len(bytes.fromhex(digest)) == 64


def test_older_hash_settings_still_verify():
    import hashlib
    salt = b"0123456789abcdef"
    digest = hashlib.scrypt(b"old password", salt=salt, n=2 ** 12, r=8, p=1)
    stored = f"scrypt$4096$8$1${salt.hex()}${digest.hex()}"
    assert verify_password("old password", stored) is True
    assert verify_password("new password", stored) is False


def test_unicode_passwords_work():
    stored = hash_password("pässwörd-密码")
    assert verify_password("pässwörd-密码", stored)
    assert not verify_password("passwood-密码", stored)


@pytest.mark.parametrize("damaged", [
    "", "not a hash", "scrypt$1$2", "md5$16384$8$1$00$00",
    "scrypt$16384$8$1$zz$zz", "scrypt$abc$8$1$00$00", None,
])
def test_damaged_hash_never_crashes_and_never_matches(damaged):
    assert verify_password("anything", damaged) is False
