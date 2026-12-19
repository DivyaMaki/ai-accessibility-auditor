from database import ping, scans_collection

ping()
print("Database connection successful!")
print("Collection:", scans_collection.name)
