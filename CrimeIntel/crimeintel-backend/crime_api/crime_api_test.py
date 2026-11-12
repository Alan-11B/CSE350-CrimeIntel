# Preview a small sample of official crime records
import argparse

from app.import_crimes import PUBLISHER_LAYER_URL, get_json

API_URL = f"{PUBLISHER_LAYER_URL}/query"

FIELDS = (
    "ObjectId,incident_number,date_reported,date_occurred,"
    "offense_classification,block_address,city,zip_code,lmpd_division"
)


# Retrieves a small sample of actual crime reports for testing
def get_crime_records(limit: int = 5) -> list[dict]:

    if not 1 <= limit <= 1000:
        raise ValueError("A single preview query supports a limit of 1–1000")
    data = get_json(API_URL, {
        "where": "1=1",
        "outFields": FIELDS,
        "returnGeometry": "false",
        "resultRecordCount": limit,
        "orderByFields": "date_reported DESC, ObjectId DESC",
        "f": "json",
    })
    # Pull out the attributes from each record
    crimes = []
    for feature in data.get("features", []):
        details = feature.get("attributes")
        if isinstance(details, dict):
            crimes.append(details)
    return crimes


# Runs the file's command line feature
def main() -> None:
    parser = argparse.ArgumentParser(description="Preview current published Louisville crime reports")
    parser.add_argument("--limit", type=int, default=5)
    args = parser.parse_args()
    crimes = get_crime_records(args.limit)
    print(f"Retrieved {len(crimes)} official incident rows (not real-time dispatch).")
    for crime in crimes:
        print(f"  {crime.get('incident_number', 'N/A')} | "
              f"{crime.get('offense_classification', 'Unknown')} | "
              f"{crime.get('block_address', 'Unspecified')} | "
              f"{crime.get('date_reported', 'No report date')}")


if __name__ == "__main__":
    main()
