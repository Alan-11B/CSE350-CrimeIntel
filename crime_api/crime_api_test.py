
import requests

# Louisville 2026 crime API
API_URL = (
    "https://services1.arcgis.com/79kfd2K6fskCAkyg/"
    "ArcGIS/rest/services/crime_data_2026/FeatureServer/0/query"
)


def get_crime_records():
    params = {
        "where": "1=1",
        "outFields": (
            "incident_number, date_occurred, "
            "offense_classification, block_address, city, zip_code"
        ),
        "returnGeometry": "false",
        "resultRecordCount": 5,
        "orderByFields": "ObjectId ASC",
        "f": "json"
    }

    try:
        response = requests.get(API_URL, params=params, timeout=30)
        response.raise_for_status()

        data = response.json()

        if "error" in data:
            print("ArcGIS API error:", data["error"])
            return []

        records = []

        for feature in data.get("features", []):
            records.append(feature["attributes"])

        return records

    except requests.exceptions.RequestException as error:
        print("Connection error:", error)
        return []


if __name__ == "__main__":
    crimes = get_crime_records()

    print(f"\nNumber of records retrieved: {len(crimes)}")

    for crime in crimes:
        print("\n-------------------------")
        print("Incident:", crime.get("incident_number"))
        print("Offense:", crime.get("offense_classification"))
        print("Date:", crime.get("date_occurred"))
        print("Address:", crime.get("block_address"))
        print("City:", crime.get("city"))
        print("ZIP:", crime.get("zip_code"))
