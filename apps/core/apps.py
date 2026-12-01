from django.apps import AppConfig


def _apply_py314_context_copy_patch():
    """Work around Python 3.14 copy(super()) incompatibility in Django 5.1 BaseContext.__copy__."""
    from django.template.context import BaseContext

    def _safe_copy(self):
        cls = self.__class__
        duplicate = cls.__new__(cls)
        duplicate.__dict__.update(self.__dict__)
        duplicate.dicts = self.dicts[:]
        return duplicate

    BaseContext.__copy__ = _safe_copy


class CoreConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.core"

    def ready(self):
        _apply_py314_context_copy_patch()
