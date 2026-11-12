# Provide the geocoding using the safe Census helper

from app.geocode_crimes import block_to_street, census_batch


# Standardizes a crime block address before the geocoding lookup.
def _address_key(block_address, city, zip_code):
    street = block_to_street(block_address)
    if not street:
        return None
    return (street, (city or "Louisville").strip(), "KY", str(zip_code or "").strip())


# Previews one approximate block location without saving it
def geocode_address(block_address, city="Louisville", zip_code=""):

    key = _address_key(block_address, city, zip_code)
    if key is None:
        return None
    matches = census_batch([("0", *key)])
    if "0" not in matches:
        return None
    lat, lon = matches["0"]
    return {
        "latitude": lat,
        "longitude": lon,
        "matched_location": f"Approximate {block_address}, {key[1]}, KY",
        "coordinate_source": "census_block_estimate",
    }


# Looks up unique crime blocks and combines matched results
def geocode_records(crimes: list[dict]) -> list[dict]:

    # Put crimes at the same block into a group.
    groups = {}
    for crime in crimes:
        key = _address_key(crime.get("block_address"), crime.get("city"), crime.get("zip_code"))
        if key is None:
            continue
        if key not in groups:
            groups[key] = []
        groups[key].append(crime)

    if not groups:
        return []

    # Look up each different block only once
    keys = list(groups.keys())
    addresses = []
    for number, key in enumerate(keys):
        street, city, state, zipcode = key
        addresses.append((str(number), street, city, state, zipcode))
    matches = census_batch(addresses)

    # Add the estimated coordinates to the matched reports
    mapped = []
    for number, key in enumerate(keys):
        location = matches.get(str(number))
        if location is None:
            continue
        for crime in groups[key]:
            result = crime.copy()
            result["latitude"] = location[0]
            result["longitude"] = location[1]
            result["matched_location"] = f"Approximate {crime.get('block_address')}, {key[1]}, KY"
            result["coordinate_source"] = "census_block_estimate"
            mapped.append(result)

    return mapped
