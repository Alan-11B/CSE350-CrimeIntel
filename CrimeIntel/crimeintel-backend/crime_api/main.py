# preview or save imported reports from the command line
import argparse

from .crime_api_test import get_crime_records
from .geocoding import geocode_records


# Locates test reports and adds any matched coordinates
def get_crimes_with_coordinates(limit: int = 5) -> list[dict]:
    crimes = get_crime_records(limit)
    print(f"Retrieved {len(crimes)} newly published incident rows.")
    matches = geocode_records(crimes)
    print(f"Census located {len(matches)} rows approximately; "
          f"{len(crimes) - len(matches)} could not be matched.")
    return matches


# Imports records then updates their locations
def sync_map_data(limit: int = 5000, retry_unmatched: bool = False) -> dict:
    from app.import_crimes import import_crimes
    from app.geocode_crimes import geocode_crimes

    imported = import_crimes(limit=limit)
    if imported.get("status") != "ok":
        raise RuntimeError(f"Import unsuccessful; map geocoding cancelled: {imported}")
    geocoded = geocode_crimes(limit=min(limit, 10000), retry_unmatched=retry_unmatched)
    return {"import": imported, "geocoding": geocoded}


# Runs command lines
def main() -> None:
    parser = argparse.ArgumentParser(description="CrimeIntel official reports + estimated block mapping")
    parser.add_argument("--limit", type=int, default=5,
                        help="Preview 1–1000 reports, or with --save import up to 20000")
    parser.add_argument("--save", action="store_true",
                        help="Import to CrimeIntel DB and run existing batch geocoder")
    parser.add_argument("--retry-unmatched", action="store_true",
                        help="Only with --save: recheck previously unmatched blocks")
    args = parser.parse_args()

    if args.save:
        report = sync_map_data(args.limit, args.retry_unmatched)
        print("Import result:", report["import"])
        print("Map geocoding result:", report["geocoding"])
        print("Open http://localhost:5173 and select Markers / Heatmap / Both.")
    else:
        if args.retry_unmatched:
            parser.error("--retry-unmatched requires --save")
        for crime in get_crimes_with_coordinates(args.limit):
            print("\nIncident:", crime.get("incident_number"))
            print("Offense:", crime.get("offense_classification"))
            print("Reported block:", crime.get("block_address"))
            print("Estimated coordinates:", crime["latitude"], crime["longitude"])
            print("Source:", crime["coordinate_source"])
        print("\nPreview only: no data was saved. Use --save to update the app.")


if __name__ == "__main__":
    main()
