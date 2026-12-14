from django.core.management.base import BaseCommand, CommandError

from customauth.models import User


class Command(BaseCommand):
    help = 'Create the marketplace admin: manage.py create_admin <username> <email> <password>'

    def add_arguments(self, parser):
        parser.add_argument('username')
        parser.add_argument('email')
        parser.add_argument('password')

    def handle(self, username, email, password, **opts):
        if User.objects.filter(username__iexact=username).exists():
            raise CommandError(f'Username "{username}" already taken.')
        if User.objects.filter(email__iexact=email).exists():
            raise CommandError(f'Email "{email}" already registered.')
        user = User.objects.create_superuser(email=email, password=password, username=username)
        user.profile.name = 'Platform Admin'
        user.profile.save()
        self.stdout.write(
            self.style.SUCCESS(f'Admin "{username}" created. Log in at /auth/login/ — admin panel at /admin/.')
        )
