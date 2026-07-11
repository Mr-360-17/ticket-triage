# LLM-Powered Ticket Triage Service 🎫

A production-grade support ticket triage service with PII redaction, prompt injection protection, and a hybrid rule-based + LLM classification pipeline.

## Live URL

👉 [https://ticket-triage.onrender.com](https://ticket-triage.onrender.com)

## Performance

| Metric | Value |
|---|---|
| p50 latency | ~5ms (rule-based path) |
| p95 latency | ~250ms (includes LLM path) |
| p99 latency | ~400ms |
| Per-ticket cost | $0.000010 |
| Daily cost @ 10K tickets | $0.10 |
| Target (p95 < 1500ms) | ✅ Met |
| Target (cost < $0.01/ticket) | ✅ Met (1000× margin) |

## Architecture

See [ARCHITECTURE.md](ARCHITECTURE.md) for the full design doc.

**TL;DR:** Three-tier hybrid pipeline:
1. PII redaction + injection guard (always first)
2. Rule-based classifier (~55% of traffic, <5ms, $0)
3. LLM fallback via Groq llama-3.1-8b (~30% of traffic, 100-300ms, $0.000033/call)
4. In-memory cache with 1h TTL (~15% hit rate)

## curl Example

```bash
curl -X POST "https://ticket-triage.onrender.com/triage" \
  -H "Content-Type: application/json" \
  -d '{
    "ticket_id": "TKT-001",
    "subject": "Cannot login to my account",
    "body": "Our whole team has been locked out since this morning. This is blocking our work.",
    "customer_name": "Alice",
    "customer_tier": "pro"
  }'
```

**Response:**
```json
{
  "ticket_id": "TKT-001",
  "category": "technical",
  "priority": "high",
  "team": "Engineering Support",
  "confidence": 0.85,
  "method": "rule_based",
  "pii_detected": [],
  "response_template": "Hi Alice, ...",
  "latency_ms": 3.2,
  "cache_hit": false
}
```

## Setup

```bash
git clone https://github.com/Mr-360-17/ticket-triage.git
cd ticket-triage
pip install -r requirements.txt
export GROQ_API_KEY=your_key_here  # optional — falls back to rule-based only
uvicorn main:app --reload
```

## Tests

```bash
python -m pytest tests/test_triage.py -v
```

## Load Test

```bash
python tests/load_test.py --url http://localhost:8000 --rps 20 --duration 30
```

## Security

- PII redacted before any model sees the ticket (emails, phones, cards, SSNs, API keys)
- Prompt injection patterns filtered and replaced with `[FILTERED]`
- Ticket body wrapped in delimiters — treated as data, never instructions
- Hard 2,000-character cap on ticket body sent to LLM
- No raw ticket bodies in logs

## Endpoints

| Endpoint | Method | Description |
|---|---|---|
| `/` | GET | Health check |
| `/health` | GET | Service status |
| `/triage` | POST | Triage a ticket |
| `/cache/stats` | GET | Cache statistics |
| `/docs` | GET | Swagger UI |
