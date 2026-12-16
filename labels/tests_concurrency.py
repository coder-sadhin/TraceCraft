"""Concurrency regression tests for replay protection and request throttling."""

from concurrent.futures import ThreadPoolExecutor
from unittest import mock

from django.db import close_old_connections
from django.test import TransactionTestCase

from labels import api_auth, ratelimit


class AtomicSecurityTests(TransactionTestCase):
    def parallel(self, function, count):
        def guarded(value):
            close_old_connections()
            try:
                return function(value)
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=count) as pool:
            return list(pool.map(guarded, range(count)))

    def test_concurrent_same_nonce_has_exactly_one_winner(self):
        results = self.parallel(lambda _: api_auth.claim_nonce('client', 'only-once'), 2)
        self.assertEqual(sorted(results), [False, True])

    @mock.patch('labels.ratelimit.time.time', return_value=60_000.0)
    def test_concurrent_requests_never_exceed_the_limit(self, _clock):
        results = self.parallel(lambda _: ratelimit.consume('test', 'client', limit=5) >= 0, 12)
        self.assertEqual(sum(results), 5)
