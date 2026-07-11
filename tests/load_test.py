"""
tests/load_test.py — Load test for the triage service.
Usage: python tests/load_test.py --url http://localhost:8000 --rps 20 --duration 30
"""
import argparse
import json
import random
import statistics
import threading
import time
import urllib.request
import urllib.error

SAMPLE_TICKETS = [
    {"subject": "Can't login to my account", "body": "I've been unable to login since this morning. Our whole team is blocked.", "tier": "pro"},
    {"subject": "Invoice looks wrong", "body": "My billing statement shows an incorrect charge. I need a refund for the extra amount.", "tier": "standard"},
    {"subject": "API returning 500 errors", "body": "Our integration keeps getting 500 errors on the /api/v2/users endpoint. This is breaking production.", "tier": "enterprise"},
    {"subject": "Feature request: dark mode", "body": "Would be great if you could add dark mode to the dashboard. Many of us work late and it would help.", "tier": "free"},
    {"subject": "Password reset not working", "body": "I requested a password reset email but never received it. Tried multiple times.", "tier": "standard"},
    {"subject": "URGENT: System outage", "body": "Complete outage. Nothing is working. Our customers are affected. This is critical and production is down.", "tier": "enterprise"},
    {"subject": "How do I export data?", "body": "I'm looking for a way to export my data to CSV. Can you help me find this feature?", "tier": "free"},
    {"subject": "Payment failed", "body": "My subscription payment keeps failing. I've updated my card but it still won't go through. Billing issue urgent.", "tier": "pro"},
]

def send_request(url: str, ticket_num: int) -> tuple[float, int, bool]:
    ticket = random.choice(SAMPLE_TICKETS)
    payload = json.dumps({
        "ticket_id"    : f"LOAD-{ticket_num:05d}",
        "subject"      : ticket["subject"],
        "body"         : ticket["body"],
        "customer_name": f"User{ticket_num}",
        "customer_tier": ticket["tier"]
    }).encode()

    req = urllib.request.Request(
        f"{url}/triage",
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST"
    )
    start = time.time()
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            data    = json.loads(resp.read())
            latency = (time.time() - start) * 1000
            return latency, resp.status, data.get("cache_hit", False)
    except urllib.error.HTTPError as e:
        return (time.time() - start) * 1000, e.code, False
    except Exception as e:
        return (time.time() - start) * 1000, 0, False


def run_load_test(url: str, rps: int, duration: int):
    print(f"\nLoad Test: {rps} RPS for {duration}s against {url}")
    print("=" * 60)

    latencies  = []
    errors     = 0
    cache_hits = 0
    lock       = threading.Lock()
    ticket_num = [0]
    stop_event = threading.Event()

    def worker():
        while not stop_event.is_set():
            with lock:
                ticket_num[0] += 1
                n = ticket_num[0]
            latency, status, cache_hit = send_request(url, n)
            with lock:
                latencies.append(latency)
                if status != 200:
                    errors += 1
                if cache_hit:
                    cache_hits += 1

    interval = 1.0 / rps
    threads  = []
    start_time = time.time()

    while time.time() - start_time < duration:
        t = threading.Thread(target=worker, daemon=True)
        t.start()
        threads.append(t)
        time.sleep(interval)

    stop_event.set()
    time.sleep(2)

    if not latencies:
        print("No results — is the server running?")
        return

    latencies.sort()
    total = len(latencies)

    print(f"\nResults ({total} requests):")
    print(f"  Errors      : {errors} ({errors/total*100:.1f}%)")
    print(f"  Cache hits  : {cache_hits} ({cache_hits/total*100:.1f}%)")
    print(f"\nLatency (ms):")
    print(f"  p50 : {latencies[int(total*0.50)]:.1f}")
    print(f"  p95 : {latencies[int(total*0.95)]:.1f}")
    print(f"  p99 : {latencies[int(total*0.99)]:.1f}")
    print(f"  Max : {max(latencies):.1f}")
    print(f"  Mean: {statistics.mean(latencies):.1f}")

    p95 = latencies[int(total*0.95)]
    print(f"\n{'✅ p95 < 1500ms TARGET MET' if p95 < 1500 else '❌ p95 > 1500ms target missed'}")
    print("=" * 60)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--url",      default="http://localhost:8000")
    parser.add_argument("--rps",      type=int, default=20)
    parser.add_argument("--duration", type=int, default=30)
    args = parser.parse_args()
    run_load_test(args.url, args.rps, args.duration)
