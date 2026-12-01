from django.core.management.base import BaseCommand

from ...core.prices import update_prices
from ...core.sde import load_sde


class Command(BaseCommand):
    help = "Load compressed ores and reprocessing yields from the EVE SDE, then fetch prices."

    def add_arguments(self, parser):
        parser.add_argument(
            "--source",
            help="Folder containing invGroups.csv, invTypes.csv, invTypeMaterials.csv, "
            "or a base URL. Defaults to Fuzzwork's latest CSV dump.",
        )
        parser.add_argument("--no-prices", action="store_true", help="Skip fetching prices.")

    def handle(self, *args, **options):
        load_sde(options.get("source"), stdout=self.stdout)
        if not options["no_prices"]:
            count = update_prices(force=True)
            self.stdout.write(self.style.SUCCESS(f"Prices updated for {count} items."))
        self.stdout.write(self.style.SUCCESS("Done."))
