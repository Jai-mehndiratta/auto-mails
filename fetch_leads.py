import os
import csv
import time
import argparse
import requests

def get_place_details(place_id, api_key):
    """
    Fetches the website and phone number of a business using its Place ID.
    Note: Detailed fields cost additional API credits.
    """
    url = "https://maps.googleapis.com/maps/api/place/details/json"
    params = {
        'place_id': place_id,
        'fields': 'website,formatted_phone_number',
        'key': api_key
    }
    try:
        response = requests.get(url, params=params)
        if response.status_code == 200:
            data = response.json().get('result', {})
            website = data.get('website', 'N/A')
            phone = data.get('formatted_phone_number', 'N/A')
            return website, phone
    except Exception as e:
        print(f"Error fetching place details for {place_id}: {e}")
    return 'N/A', 'N/A'

def get_hvac_companies(location, api_key):
    """
    Queries Google Places API for HVAC companies in a specific location.
    """
    url = "https://maps.googleapis.com/maps/api/place/textsearch/json"
    params = {
        'query': f'HVAC companies in {location}',
        'key': api_key
    }
    
    companies = []
    next_page_token = None
    
    print(f"Searching for HVAC companies in: {location}...")
    
    while True:
        if next_page_token:
            params['pagetoken'] = next_page_token
            # Google requires a short delay before the next page token is valid
            time.sleep(2)
            
        try:
            response = requests.get(url, params=params)
            if response.status_code != 200:
                print(f"API Error ({response.status_code}): {response.text}")
                break
                
            data = response.json()
            results = data.get('results', [])
            
            for result in results:
                name = result.get('name')
                address = result.get('formatted_address')
                place_id = result.get('place_id')
                
                print(f"Found: {name}")
                # Fetch details (website, phone) using Place Details API
                website, phone = get_place_details(place_id, api_key)
                
                companies.append({
                    'Name': name,
                    'Address': address,
                    'Website': website,
                    'Phone': phone
                })
                
            next_page_token = data.get('next_page_token')
            if not next_page_token:
                break
                
        except Exception as e:
            print(f"Request failed: {e}")
            break
            
    return companies

def main():
    parser = argparse.ArgumentParser(description="Fetch public business info from Google Places API.")
    parser.add_argument("--location", required=True, help="City or region to search (e.g., 'Chicago, IL' or 'Toronto, ON')")
    parser.add_argument("--output", default="hvac_companies.csv", help="Output CSV file path")
    args = parser.parse_args()

    # Load API key from environment variable for security
    api_key = os.environ.get("GOOGLE_PLACES_API_KEY")
    if not api_key:
        print("Error: GOOGLE_PLACES_API_KEY environment variable is not set.")
        print("Please set it in your terminal:")
        print("  Windows Command Prompt: set GOOGLE_PLACES_API_KEY=your_key")
        print("  Windows PowerShell:     $env:GOOGLE_PLACES_API_KEY=\"your_key\"")
        print("  macOS/Linux:            export GOOGLE_PLACES_API_KEY=\"your_key\"")
        return

    results = get_hvac_companies(args.location, api_key)
    
    if not results:
        print("No companies found or query failed.")
        return

    # Write to CSV
    keys = results[0].keys()
    with open(args.output, 'w', newline='', encoding='utf-8') as output_file:
        dict_writer = csv.DictWriter(output_file, fieldnames=keys)
        dict_writer.writeheader()
        dict_writer.writerows(results)
        
    print(f"\nSuccessfully saved {len(results)} companies to {args.output}")

if __name__ == "__main__":
    main()
