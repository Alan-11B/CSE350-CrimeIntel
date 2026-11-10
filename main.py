
import time

from crime_api.crime_api_test import get_crime_records
from crime_api.geocoding import geocode_address


def get_crimes_with_coordinates():

    # Step 1: Retrieve crime records
    crimes = get_crime_records()

    results = []

    print(f"\nRetrieved {len(crimes)} crime records.")

    # Step 2: Geocode each crime address
    for index, crime in enumerate(crimes):

        # Respect the geocoding service's one-request-per-second limit
        if index > 0:
            time.sleep(1.1)

        location = geocode_address(
            crime["block_address"],
            crime["city"],
            crime["zip_code"]
        )

        # Step 3: Combine crime information and coordinates
        if location:
            crime_with_location = crime.copy()

            crime_with_location["latitude"] = location["latitude"]
            crime_with_location["longitude"] = location["longitude"]
            crime_with_location["matched_location"] = (
                location["matched_location"]
            )

            results.append(crime_with_location)

            print("\nCrime:", crime["incident_number"])
            print("Offense:", crime["offense_classification"])
            print("Latitude:", location["latitude"])
            print("Longitude:", location["longitude"])

        else:
            print(
                "\nCould not geocode:",
                crime["block_address"]
            )

    return results


if __name__ == "__main__":

    mapped_crimes = get_crimes_with_coordinates()

    print("\n============================")
    print("FINAL RESULTS")
    print("============================")
    print("Crimes retrieved with coordinates:", len(mapped_crimes))
