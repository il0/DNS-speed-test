import asyncio
import time
import csv
import json
import os
import sys
from datetime import datetime
import dns.resolver

# --- Configuration ---
CSV_FILE = "dns_stats.csv"
HTML_FILE = "dns_report.html"
LOCATIONS_FILE = "locations.txt"

PROVIDERS = {
    "Cloudflare": "1.1.1.1",
    "Google": "8.8.8.8",
    "Quad9": "9.9.9.9",
    "OpenDNS": "208.67.222.123",
    "Norton": "199.85.126.20",
    "CleanBrowsing": "185.228.168.168",
    "Level3": "4.2.2.1",
    "Neustar": "156.154.70.3",
    "Comodo": "8.26.56.26",
    "NextDNS": "45.90.28.202",
    "Gcore": "95.85.95.85",
    "Yandex": "77.88.8.8",
    "Verisign": "64.6.64.6",
    "DNS.WATCH": "84.200.69.80",
    "AdGuard": "94.140.14.14",
}

DOMAINS = [
    "www.google.com", "amazon.com", "facebook.com", 
    "www.youtube.com", "www.reddit.com", "wikipedia.org", 
    "twitter.com", "gmail.com", "whatsapp.com"
]

# --- Location Management ---
def get_location():
    existing_locations = []
    if os.path.exists(LOCATIONS_FILE):
        with open(LOCATIONS_FILE, "r") as f:
            existing_locations = [line.strip() for line in f if line.strip()]

    if not existing_locations:
        print("No existing locations found.")
        loc = input("Enter new location name (e.g., 'Home', 'Office', 'VPN-Finland'): ").strip()
        if not loc: loc = "Unknown"
    else:
        print("\nExisting locations:")
        for i, loc in enumerate(existing_locations, 1):
            print(f"{i}) {loc}")
        print("n) New location")
        
        choice = input(f"Choose a location (1-{len(existing_locations)} or n): ").strip().lower()
        if choice == 'n':
            loc = input("Enter new location name: ").strip()
            if not loc: loc = "Unknown"
        elif choice.isdigit() and 1 <= int(choice) <= len(existing_locations):
            loc = existing_locations[int(choice)-1]
        else:
            print("Invalid choice, using 'Unknown'")
            loc = "Unknown"

    # Save if new
    if loc not in existing_locations:
        with open(LOCATIONS_FILE, "a") as f:
            f.write(loc + "\n")
    
    return loc

# --- Speed Testing Logic ---
async def test_provider(name, ip, domains):
    resolver = dns.resolver.Resolver(configure=False)
    resolver.nameservers = [ip]
    resolver.timeout = 2.0
    resolver.lifetime = 2.0
    
    latencies = []
    for domain in domains:
        start = time.perf_counter()
        try:
            # Run in thread to avoid blocking the event loop
            await asyncio.to_thread(resolver.resolve, domain, 'A')
            end = time.perf_counter()
            latencies.append((end - start) * 1000) # ms
        except Exception:
            latencies.append(2000.0) # Penalty for timeout/error
            
    avg = sum(latencies) / len(latencies)
    return {"provider": name, "ip": ip, "avg": round(avg, 2), "latencies": latencies}

async def run_tests(location):
    print(f"Testing {len(PROVIDERS)} providers across {len(DOMAINS)} domains...")
    tasks = [test_provider(name, ip, DOMAINS) for name, ip in PROVIDERS.items()]
    results = await asyncio.gather(*tasks)
    
    # Sort by fastest
    results.sort(key=lambda x: x['avg'])
    
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    
    # Save to CSV
    # If the file exists but has the old header, we might want to reset it or handle it.
    # For simplicity, if the first line doesn't contain "IP", we'll overwrite it to fix the structure.
    file_needs_header = True
    if os.path.isfile(CSV_FILE):
        with open(CSV_FILE, "r") as f:
            first_line = f.readline()
            if "IP" in first_line:
                file_needs_header = False
            else:
                # Old format, let's archive it and start fresh to avoid corruption
                os.rename(CSV_FILE, f"{CSV_FILE}.old")
                file_needs_header = True

    with open(CSV_FILE, "a", newline='') as f:
        writer = csv.writer(f)
        if file_needs_header:
            writer.writerow(["Timestamp", "Location", "Provider", "IP", "AverageLatency"])
        for r in results:
            writer.writerow([timestamp, location, r['provider'], r['ip'], r['avg']])
            
    return results, timestamp

# --- HTML Generation ---
def generate_html(current_results, location):
    # Load all historical data for the graph
    history = []
    if os.path.exists(CSV_FILE):
        with open(CSV_FILE, "r") as f:
            reader = csv.DictReader(f)
            history = list(reader)

    # Prepare data for Chart.js
    # We want a trend line for each provider
    providers_in_history = sorted(list(set(h['Provider'] for h in history)))
    labels = sorted(list(set(h['Timestamp'] for h in history)))[-20:] # Last 20 test runs
    
    datasets = []
    for p in providers_in_history:
        data = []
        for l in labels:
            # Find the entry for this provider at this timestamp
            match = next((h for h in history if h['Provider'] == p and h['Timestamp'] == l), None)
            data.append(float(match['AverageLatency']) if match else None)
        
        datasets.append({
            "label": p,
            "data": data,
            "fill": False,
            "borderWidth": 2
        })

    html_template = f"""
<!DOCTYPE html>
<html>
<head>
    <title>DNS Speed Test Report</title>
    <script src="https://cdn.jsdelivr.net/npm/chart.js"></script>
    <style>
        body {{ font-family: sans-serif; margin: 40px; background: #f4f4f9; }}
        .container {{ max-width: 1000px; margin: auto; background: white; padding: 20px; border-radius: 8px; box-shadow: 0 2px 10px rgba(0,0,0,0.1); }}
        h1, h2 {{ color: #333; }}
        table {{ width: 100%; border-collapse: collapse; margin-top: 20px; }}
        th, td {{ padding: 12px; border: 1px solid #ddd; text-align: left; }}
        th {{ background-color: #f8f9fa; }}
        tr:nth-child(even) {{ background-color: #f9f9f9; }}
        .fastest {{ font-weight: bold; color: green; }}
    </style>
</head>
<body>
    <div class="container">
        <h1>DNS Performance Dashboard</h1>
        <p>Latest Test: <strong>{current_results[0]['avg']}ms</strong> (Fastest: {current_results[0]['provider']}) at <strong>{location}</strong></p>
        
        <h2>Long Term Trends (Last 20 Runs)</h2>
        <canvas id="trendChart"></canvas>

        <h2>Latest Results (Sorted by Speed)</h2>
        <table>
            <thead>
                <tr>
                    <th>Rank</th>
                    <th>Provider</th>
                    <th>IP</th>
                    <th>Avg Latency (ms)</th>
                </tr>
            </thead>
            <tbody>
                {"".join(f"<tr><td>{i+1}</td><td class='{'fastest' if i==0 else ''}'>{r['provider']}</td><td>{r['ip']}</td><td>{r['avg']}</td></tr>" for i, r in enumerate(current_results))}
            </tbody>
        </table>
    </div>

    <script>
        const ctx = document.getElementById('trendChart').getContext('2d');
        new Chart(ctx, {{
            type: 'line',
            data: {{
                labels: {json.dumps(labels)},
                datasets: {json.dumps(datasets)}
            }},
            options: {{
                responsive: true,
                scales: {{
                    y: {{ title: {{ display: true, text: 'Latency (ms)' }}, beginAtZero: false }}
                }},
                plugins: {{ legend: {{ position: 'bottom' }} }}
            }}
        }});
    </script>
</body>
</html>
"""
    with open(HTML_FILE, "w") as f:
        f.write(html_template)
    print(f"Report generated: {HTML_FILE}")

# --- Main ---
async def main():
    try:
        location = get_location()
        results, timestamp = await run_tests(location)
        
        print(f"\nResults for {location} ({timestamp}):")
        print(f"{'Provider':<20} {'IP':<15} {'Avg Latency':<15}")
        print("-" * 50)
        for r in results:
            print(f"{r['provider']:<20} {r['ip']:<15} {r['avg']:>10} ms")
            
        generate_html(results, location)
        
    except KeyboardInterrupt:
        print("\nCancelled.")
        sys.exit(0)

if __name__ == "__main__":
    asyncio.run(main())
