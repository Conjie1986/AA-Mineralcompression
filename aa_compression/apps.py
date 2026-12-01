from django.apps import AppConfig

from . import __version__


class AaCompressionConfig(AppConfig):
    name = "aa_compression"
    label = "aa_compression"
    verbose_name = f"Compression Planner v{__version__}"
    default_auto_field = "django.db.models.AutoField"
