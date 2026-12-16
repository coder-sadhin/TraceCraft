from django.db import models


class LoginThrottle(models.Model):
    """Persistent failure counter for one email address and client network."""

    key = models.CharField(max_length=64, unique=True)
    failures = models.PositiveIntegerField(default=0)
    window_started = models.DateTimeField()
    locked_until = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = 'Login throttle'
