"""Build planner/data/{truck_stops,cities}.csv from the raw fuel CSV and the Census gazetteer."""
import csv
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand

from planner.repositories import CITY_COLUMNS, STOP_COLUMNS
from planner.dataset_builder import build_truck_stops, load_gazetteer

UNMATCHED_PREVIEW = 20


class Command(BaseCommand):
    help = "Dedupe and geocode the raw fuel price CSV into the datasets served by the API."

    def add_arguments(self, parser) -> None:
        raw = settings.BASE_DIR / "data" / "raw"
        parser.add_argument("--fuel-csv", type=Path, default=raw / "fuel-prices-for-be-assessment.csv")
        parser.add_argument(
            "--gazetteer",
            type=Path,
            nargs="+",
            default=[
                raw / "gazetteer" / "2024_Gaz_place_national.txt",
                raw / "gazetteer" / "2024_Gaz_cousubs_national.txt",
            ],
            help="Census gazetteer files in priority order (places first, county subdivisions as fallback).",
        )

    def handle(self, *args, fuel_csv: Path, gazetteer: list[Path], **options) -> None:
        places = load_gazetteer(*gazetteer)
        stops, report = build_truck_stops(fuel_csv, places)

        with (settings.PLANNER_DATA_DIR / "cities.csv").open("w", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle)
            writer.writerow(CITY_COLUMNS)
            for place in sorted(places.values(), key=lambda p: (p.state, p.name)):
                writer.writerow([place.state, place.name, f"{place.location.lat:.5f}", f"{place.location.lng:.5f}"])

        with (settings.PLANNER_DATA_DIR / "truck_stops.csv").open("w", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle)
            writer.writerow(STOP_COLUMNS)
            for stop in stops:
                writer.writerow(
                    [stop.opis_id, stop.name, stop.address, stop.city, stop.state, stop.price_per_gallon,
                     f"{stop.location.lat:.5f}", f"{stop.location.lng:.5f}"]
                )

        self.stdout.write(
            f"rows read: {report.rows_read}\n"
            f"non-US rows dropped: {report.non_us_rows}\n"
            f"duplicate listings merged (lowest price kept): {report.duplicate_rows_merged}\n"
            f"unmatched city rows dropped: {len(report.unmatched)}\n"
            f"truck stops written: {report.stops_written}\n"
            f"places written: {len(places)}"
        )
        if report.unmatched:
            preview = ", ".join(sorted(set(report.unmatched))[:UNMATCHED_PREVIEW])
            self.stdout.write(f"unmatched examples: {preview}")
