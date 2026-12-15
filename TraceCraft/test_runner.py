"""Test runner that keeps uploaded files out of the real media folder."""

import shutil
import tempfile

from django.conf import settings
from django.test.runner import DiscoverRunner


class TempMediaTestRunner(DiscoverRunner):
    def setup_test_environment(self, **kwargs):
        super().setup_test_environment(**kwargs)
        self._real_media = settings.MEDIA_ROOT
        self._tmp_media = tempfile.mkdtemp(prefix='tracecraft-test-media-')
        settings.MEDIA_ROOT = self._tmp_media

    def teardown_test_environment(self, **kwargs):
        settings.MEDIA_ROOT = self._real_media
        shutil.rmtree(self._tmp_media, ignore_errors=True)
        super().teardown_test_environment(**kwargs)
