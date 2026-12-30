"""The passwords an administrator has Matty make: what the server takes, and how much chance is in them."""

import secrets
import string
import unicodedata
import unittest
from math import comb, log2
from unittest.mock import patch

from matty import extra_admin
from matty.extra_admin import MM, Admin, make_password

SYMBOLS = " !\"\\#$%&'()*+,-./:;<=>?@[]^_`|~"
PLAIN = "".join(extra_admin.PASSWORD_CLASSES)


def server_takes(password, least):
    """Mattermost's own check (IsPasswordValidWithSettings, 12.2): bytes, and plain ASCII for the classes."""
    classes = (string.ascii_lowercase, string.ascii_uppercase, string.digits, SYMBOLS)
    return least <= len(password.encode()) <= 72 and all(set(password) & set(c) for c in classes)


def bits(least):
    """Every password that passes is as likely as the next: the logarithm of how many there are."""
    length, sizes = extra_admin.PASSWORD_LENGTH, [len(c) for c in extra_admin.PASSWORD_CLASSES]
    count = 0
    for extended in range(length + 1):
        plain = length - extended
        if least <= plain + 2 * extended <= extra_admin.PASSWORD_MAX_BYTES:
            # The plain ones with every class among them: all, less those without one, and so on.
            every = 0
            for without in range(16):
                left = sum(size for i, size in enumerate(sizes) if not without >> i & 1)
                every += (-1) ** without.bit_count() * left**plain
            count += comb(length, extended) * len(extra_admin.PASSWORD_EXTENDED) ** extended * every
    return log2(count)


class Api:
    """A signed-in server that only knows the administrator and its password rule."""

    base, my_id, token = "https://chat.example", "root", "token"

    def __init__(self, config):
        self.config = config

    def request(self, method, path, done, body=None, **_):
        if path == MM + "/users/me":
            done({"id": "root", "roles": "system_user system_admin"}, "", 200, {})
        elif path.startswith(MM + "/config/client"):
            done(self.config, "" if self.config is not None else "No answer.", 200, {})
        else:
            done(None, "Not here.", 404, {})


class MadePasswords(unittest.TestCase):
    def test_the_server_takes_every_one(self):
        # Whatever length it asks for, up to the 72 bytes it takes at most.
        for least in (0, 5, 8, 14, 20, 44, 60, 64, 70, 71, 72, 99):
            with self.subTest(least=least):
                for _ in range(100):
                    made = make_password(least)
                    self.assertTrue(server_takes(made, min(least, 72)), made)
                    self.assertEqual(len(made), extra_admin.PASSWORD_LENGTH)
                    self.assertFalse(set(made) - set(PLAIN + extra_admin.PASSWORD_EXTENDED))
                    self.assertTrue(set(made) & set(extra_admin.PASSWORD_EXTENDED), made)

    def test_at_least_300_bits_of_entropy(self):
        # Victor, 2026-12-30: "a minimum of 300 bits of entropy".
        for least in range(73):
            self.assertGreaterEqual(bits(least), 300, f"a server that asks for {least}")
        self.assertAlmostEqual(bits(5), 311.5, delta=0.1)
        # What is left when a server insists on all 72 bytes.
        self.assertAlmostEqual(bits(72), 305.3, delta=0.1)

    def test_every_draw_is_the_systems_and_from_all_characters_alike(self):
        # What the count of bits above rests on.
        with patch.object(extra_admin.secrets, "choice", wraps=secrets.choice) as choice:
            made = make_password()
        self.assertEqual(
            {call.args for call in choice.call_args_list}, {(PLAIN + extra_admin.PASSWORD_EXTENDED,)}
        )
        drawn = choice.call_count
        self.assertTrue(drawn and drawn % len(made) == 0, "nothing of a refused one is kept")

    def test_every_character_has_its_turn_in_every_place(self):
        many = [make_password() for _ in range(2000)]
        self.assertEqual(len(set(many)), 2000)
        self.assertEqual(set("".join(many)), set(PLAIN + extra_admin.PASSWORD_EXTENDED))
        for place, seen in enumerate(zip(*many, strict=True)):
            self.assertGreater(len(set(seen)), 140, f"place {place}")

    def test_the_extended_ones_can_be_seen_and_nothing_rewrites_them(self):
        extended = extra_admin.PASSWORD_EXTENDED
        self.assertEqual((len(extended), len(set(extended))), (79, 79))
        for c in extended:
            with self.subTest(character=c):
                self.assertTrue(0xA1 <= ord(c) <= 0xFF)
                self.assertNotIn(unicodedata.category(c)[0], "CZ")
                # The forms text is put into on its way (a web form, an identifier) leave it as it is.
                for form in ("NFC", "NFKC"):
                    self.assertEqual(unicodedata.normalize(form, c), c)
        self.assertFalse(set(extended) & set("©®"), "chats draw these as emoji")

    def test_generate_goes_by_what_the_server_asks_for(self):
        for config, least in (
            ({"PasswordMinimumLength": "72"}, 72),
            ({"PasswordMinimumLength": "8"}, 8),
            ({"PasswordMinimumLength": "soon"}, 0),
            ({"PasswordMinimumLength": None}, 0),
            ({}, 0),
            (None, 0),
        ):
            with self.subTest(config=config):
                admin = Admin(Api(config))
                admin.openAdmin("")
                self.assertTrue(admin._is_admin)
                for _ in range(20):
                    self.assertTrue(server_takes(admin.makePassword(), least))


if __name__ == "__main__":
    unittest.main()
