"""New passwords must be hashed with Argon2, and old ones must still work.

argon2-cffi had been a dependency since the security pass, but PASSWORD_HASHERS
was never set, so Django used its default order and every password was actually
hashed with PBKDF2. The dependency was there; the hashing was not.

Argon2 is memory-hard where PBKDF2 is not: an attacker pays RAM per guess rather
than CPU alone, which is what makes offline cracking at scale expensive.
"""
from django.contrib.auth.hashers import check_password, make_password
from django.test import TestCase

from accounts.models import User


class PasswordHashingTests(TestCase):
    def test_a_new_password_is_hashed_with_argon2(self):
        user = User.objects.create_user(
            username='hashme', email='h@example.com', password='Test-Pass-123!')
        self.assertTrue(user.password.startswith('argon2$'),
                        f'expected an argon2 hash, got {user.password[:24]}')

    def test_the_password_still_verifies(self):
        user = User.objects.create_user(
            username='hashme2', email='h2@example.com', password='Test-Pass-123!')
        self.assertTrue(user.check_password('Test-Pass-123!'))
        self.assertFalse(user.check_password('wrong-password'))

    def test_a_password_hashed_before_the_change_still_works(self):
        """Existing users must not be locked out. The older hashers are kept in
        the list precisely so their stored hashes still verify."""
        legacy = make_password('Old-Pass-123!',
                               hasher='pbkdf2_sha256')
        self.assertTrue(check_password('Old-Pass-123!', legacy))

    def test_logging_in_upgrades_a_legacy_hash_to_argon2(self):
        """Django re-hashes on a successful check, so the estate migrates itself
        as people log in — no bulk reset needed."""
        user = User.objects.create_user(
            username='legacy', email='l@example.com', password='x')
        user.password = make_password('Old-Pass-123!', hasher='pbkdf2_sha256')
        user.save(update_fields=['password'])
        self.assertTrue(user.password.startswith('pbkdf2_'))

        self.client.login(username='legacy', password='Old-Pass-123!')
        user.refresh_from_db()
        self.assertTrue(user.password.startswith('argon2$'),
                        'a successful login should have upgraded the hash')
