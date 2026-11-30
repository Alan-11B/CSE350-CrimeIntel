# CrimeIntel

### SETTING UP CRIMEINTEL

run in PowerShell:

### Initializing The Backend

```powershell
# Go to the destination where CrimeIntel is located
cd "...CrimeIntel\crimeintel-backend"

# Create a virtual environment
py -m venv .venv

# Install the Python dependencies
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

# Create the configurations
Copy-Item .env.example .env

# Import the Geocode (5000)
.\.venv\Scripts\python.exe main.py --save --limit 5000
```

### Running the Backend

```
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload
```

Open http://localhost:8000/docs

### Initializing The Frontend (Open a Second PowerShell Terminal)

```
# Navigate to where the frontend is located
cd "...\CrimeIntel\crimeintel-frontend"

# Install the dependencies
npm.cmd install
```

### Running the Frontend
```
# Start React
npm.cmd run dev
```

Open http://localhost:5173

### IMPORTANT

After the installation, you only need to do the `Running the Backend & Frontend Portion`

Make sure both terminals are up while opening the local hosts

## Code testing

- Backend: 17 Python tests
- Frontend: 4 JavaScript helper tests

## Note

- This is not updated live but updated weekly.
- API source: `https://services1.arcgis.com/79kfd2K6fskCAkyg/arcgis/rest/services/crime_data_2026/FeatureServer/0`
- The backend imports the **newest 5,000 available reports** by `date_reported` and rechecks the publisher **every 30 minutes** while FastAPI is running. 
- The application only counts **imported records**
- Do not treat report time as offense time.
- Make sure it's in the correct year for the dataset
