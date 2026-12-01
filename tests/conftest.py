"""Pytest fixtures and Python 3.14 compatibility shim for Django 5.1 test Client."""
from copy import copy
import pytest
from django.core.management import call_command
from django.template.context import BaseContext


def _py314_safe_context_copy(self):
    cls = self.__class__
    duplicate = cls.__new__(cls)
    duplicate.__dict__.update(self.__dict__)
    duplicate.dicts = self.dicts[:]
    return duplicate


BaseContext.__copy__ = _py314_safe_context_copy


@pytest.fixture(scope="session", autouse=True)
def _seed_test_database(django_db_setup, django_db_blocker):
    with django_db_blocker.unblock():
        call_command("loaddata", "vessels", "ports", "routes", "assumptions")
        call_command("import_dataset")
