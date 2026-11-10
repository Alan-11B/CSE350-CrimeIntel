
import requests

GEOCODING_URL = "https://nominatim.openstreetmap.org/search"

HEADERS = {
    "User-Agent": "CrimeIntelStudentProject/1.0"
}


def geocode_address(block_address, city, zip_code):

    # Simplify the block address
    street = block_address.replace(" BLOCK ", " ")
    parts = street.split(" ", 1)

    if len(parts) == 2 and parts[0].isdigit():
        street = parts[1]

    address = f"{street}, {city}, KY {zip_code}, USA"

    params = {
        "q": address,
        "format": "jsonv2",
        "limit": 1,
        "countrycodes": "us"
    }

    try:
        response = requests.get(
            GEOCODING_URL,
            params=params,
            headers=HEADERS,
            timeout=30
        )

        response.raise_for_status()
        results = response.json()

        if not results:
            print("No coordinates found for:", address)
            return None

        result = results[0]

        return {
            "latitude": float(result["lat"]),
            "longitude": float(result["lon"]),
            "matched_location": result["display_name"]
        }

    except requests.exceptions.RequestException as error:
        print("Geocoding error:", error)
        return None


if __name__ == "__main__":

    from crime_api_test import get_crime_records

    crimes = get_crime_records()

    if crimes:
        first_crime = crimes[0]

        location = geocode_address(
            first_crime["block_address"],
            first_crime["city"],
            first_crime["zip_code"]
        )

        if location:
            print("\nGeocoding successful!")
            print("Latitude:", location["latitude"])
            print("Longitude:", location["longitude"])
            print("Matched location:", location["matched_location"])
