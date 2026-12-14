# management/commands/renameproject.py

import os
import glob
from django.conf import settings
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = 'Renames the Project'

    def add_arguments(self, parser):
        parser.add_argument(
            'old', type=str, help="current project name"
        )
        parser.add_argument(
            'new', type=str, help="new project name"
        )

    def handle(self, *args, **options):
        old = options["old"]
        new = options["new"]

        base = str(settings.BASE_DIR)
        projectfiles = []
        managefile = os.path.join(base, "manage.py")
        projectfiles.append(managefile)
        projectfiles += glob.glob(
            os.path.join(base, old, "**", "*.py"), recursive=True
        )
        for pythonfile in projectfiles:
            with open(pythonfile, 'r', encoding='utf-8') as file:
                filedata = file.read()

            filedata = filedata.replace(old, new)

            with open(pythonfile, 'w', encoding='utf-8') as file:
                file.write(filedata)
        os.rename(os.path.join(base, old), os.path.join(base, new))
