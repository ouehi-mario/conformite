#!/usr/bin/env python
"""Commandes Django de la version web « Traçabilité cacao » (ex. python manage.py runserver)."""

import os
import sys


def main() -> None:
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "site_traca.settings")
    from django.core.management import execute_from_command_line
    execute_from_command_line(sys.argv)


if __name__ == "__main__":
    main()
