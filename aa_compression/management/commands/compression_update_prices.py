from django.core.management.base import BaseCommand

from ...core.prices import update_prices


class Command(BaseCommand):
    help = "Refresh market prices for compressed ores and minerals."

    def handle(self, *args, **options):
        count = update_prices(force=True)
        self.stdout.write(self.style.SUCCESS(f"Prices updated for {count} items."))
