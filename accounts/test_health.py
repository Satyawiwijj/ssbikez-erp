"""The health endpoints must answer without a session and tell the truth.

There was no health endpoint at all before this. Hosting platforms fall back to
"did the process start", which is true well before the app can serve a request --
so an instance whose database is unreachable would look healthy and be given
traffic.
"""
from unittest.mock import patch

from django.test import TestCase
from django.urls import reverse


class HealthEndpointTests(TestCase):
    def test_liveness_answers_without_a_login(self):
        response = self.client.get(reverse('health_live'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['status'], 'ok')

    def test_readiness_answers_without_a_login(self):
        response = self.client.get(reverse('health_ready'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['checks']['database'], 'ok')

    def test_readiness_reports_503_when_the_database_is_unreachable(self):
        """The whole point: a database outage must take the instance out of
        rotation rather than leave it serving errors to users."""
        with patch('ssbikez.health.connection') as fake:
            fake.cursor.side_effect = RuntimeError('connection refused')
            response = self.client.get(reverse('health_ready'))
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()['check'], 'database')

    def test_liveness_stays_up_when_the_database_is_unreachable(self):
        """Liveness must NOT depend on the database. If it did, a database blip
        would restart every container, which cannot fix a database."""
        with patch('ssbikez.health.connection') as fake:
            fake.cursor.side_effect = RuntimeError('connection refused')
            response = self.client.get(reverse('health_live'))
        self.assertEqual(response.status_code, 200)

    def test_no_credentials_leak_in_the_failure_response(self):
        with patch('ssbikez.health.connection') as fake:
            fake.cursor.side_effect = RuntimeError(
                'could not connect to host=db user=admin password=hunter2')
            response = self.client.get(reverse('health_ready'))
        body = response.content.decode()
        self.assertNotIn('password', body)
        self.assertNotIn('hunter2', body)
