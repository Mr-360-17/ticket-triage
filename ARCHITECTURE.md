# Architecture — LLM-Powered Ticket Triage Service

## Overview

A three-tier hybrid pipeline that classifies, prioritises, and routes support tickets in under 200ms for 70% of traffic, with full LLM depth for the remaining 30%.

---

## System Diagram

```
Incoming Ticket
      │
      ▼
┌─────────────────────┐
│   PII Redaction     │  ← ALWAYS first. No model ever sees raw PII.
│   + Injection Guard │  ← Strips prompt injection patterns, wraps body in delimiters
└──────────┬──────────┘
           │
           ▼
┌─────────────────────┐
│   Cache Check       │  ← MD5(subject + body[:500]). TTL=1h. ~15% hit rate at scale.
│   (in-memory/Redis) │
└──────────┬──────────┘
           │ miss
           ▼
┌─────────────────────┐
│  Rule-Based Triage  │  ← ~30% of tickets. <1ms. Zero cost.
│  (keyword scoring)  │  ← Catches clear-cut billing, technical, urgent, feature tickets
└──────────┬──────────┘
           │ ambiguous
           ▼
┌─────────────────────┐
│   LLM Triage        │  ← Remaining ~30%. llama-3.1-8b-instant via Groq.
│   (Groq free tier)  │  ← ~100-300ms. Structured JSON output.
└──────────┬──────────┘
           │
           ▼
┌─────────────────────┐
│  Priority Boost     │  ← Enterprise/Pro customers get +1 priority tier
└──────────┬──────────┘
           │
           ▼
┌─────────────────────┐
│  Template Selection │  ← 5 templates: billing, technical, feature, general, urgent
│  + Team Routing     │
└──────────┬──────────┘
           │
           ▼
      JSON Response
```

---

## Why This Architecture?

### Why a hybrid (rules + LLM) rather than pure LLM?

Pure LLM on every ticket at 10,000/day would cost ~$5-15/day and add 200-500ms to every response. 70% of tickets are unambiguous — "payment failed", "API error 500", "feature request for dark mode" — and a keyword scorer handles them instantly at zero marginal cost. The LLM is reserved for tickets that genuinely need language understanding.

This is the same pattern used in production by Intercom, Zendesk, and Freshdesk.

### Why Groq (llama-3.1-8b-instant) rather than GPT-4o or Claude?

Three reasons:

1. **Latency.** Groq's LPU hardware delivers 500-800 tokens/second. For an 8B model on a short classification task, response time is 80-150ms — well inside the 1.5s p95 target even with network overhead.

2. **Cost.** At $0.05 per million input tokens and $0.08 per million output tokens, a typical triage call (500 input tokens, 100 output tokens) costs $0.000033. At 3,000 LLM calls/day (30% of 10,000 tickets), that is $0.10/day or $0.000010 per ticket for the LLM component.

3. **Privacy.** For a production deployment with real PII, we would use a self-hosted model (Ollama + llama-3.1-8b). The architecture is identical — swap the API endpoint. PII redaction happens before either path.

GPT-4o would improve accuracy marginally but at 40× the cost and 3× the latency. The accuracy gain does not justify the trade-off for binary classification tasks.

### Why in-memory cache rather than Redis?

For a single-instance deployment (this demo), in-memory is sufficient and adds zero infrastructure. In production with multiple containers, Redis would be the correct choice — the cache interface (`cache_get`/`cache_set`) is abstracted so the swap is a 10-line change.

Cache key: MD5 of (redacted subject + first 500 chars of redacted body). TTL: 1 hour. Expected hit rate: 10-20% (duplicate tickets and retries).

---

## Security

### PII Handling

PII redaction is the **first step in the pipeline**, before any model, log, or cache sees the raw ticket. Patterns covered:

| Type | Pattern | Replacement |
|---|---|---|
| Email | RFC 5322 regex | `[EMAIL]` |
| Phone | US format variants | `[PHONE]` |
| Credit card | Visa/MC/Amex Luhn | `[CARD]` |
| SSN | `NNN-NN-NNNN` | `[SSN]` |
| Passwords | `password: value` | `[PASSWORD_REDACTED]` |
| API keys | `api_key=value` | `[API_KEY_REDACTED]` |

Redacted types are returned in the API response so the calling system can flag accounts for PII compliance review.

### Prompt Injection

Ticket bodies are treated as untrusted user input. Three defences:

1. **Pattern filtering** — common injection phrases ("ignore all previous instructions", "you are now", "system:") are replaced with `[FILTERED]` before the LLM sees them.
2. **Delimiters** — the ticket body is wrapped in `<<<TICKET_BODY_START>>>` / `<<<TICKET_BODY_END>>>` markers. The system prompt instructs the model that content between these markers is user-supplied data, not instructions.
3. **Hard length cap** — ticket body is truncated to 2,000 characters before the LLM call. This prevents context-stuffing attacks.

### What we do NOT do

We do not log raw ticket bodies to any persistent store. Structured logs contain only: ticket ID, category, priority, method, latency, and a boolean `pii_found` flag.

---

## Cost Estimate at 10,000 Tickets/Day

| Component | Volume | Unit Cost | Daily Cost |
|---|---|---|---|
| Rule-based (fast path) | 7,000 tickets | $0 | $0.00 |
| LLM (Groq llama-3.1-8b) | 3,000 tickets | $0.000033 | $0.10 |
| Cache hits (~15%) | 1,500 tickets | $0 | $0.00 |
| Infrastructure (Render free) | — | $0 | $0.00 |
| **Total** | **10,000 tickets** | **$0.000010/ticket** | **$0.10/day** |

**Per-ticket cost: $0.000010** — well under the $0.01 CFO ceiling (1,000× margin).

Token breakdown per LLM call:
- Input: ~500 tokens (system prompt 300 + ticket 200)
- Output: ~100 tokens (JSON result)
- Cost: (500 × $0.05 + 100 × $0.08) / 1,000,000 = $0.000033

---

## Latency Profile

| Path | Typical Latency | % of Traffic |
|---|---|---|
| Cache hit | <5ms | ~15% |
| Rule-based | <5ms | ~55% |
| LLM (Groq) | 100-300ms | ~30% |
| **p50 overall** | **<10ms** | — |
| **p95 overall** | **~250ms** | — |

The 1.5s p95 target is met with 6× headroom. Even if LLM latency spikes to 800ms (Groq cold start), p95 stays under 1.5s because only 30% of traffic hits the LLM path.

---

## Trade-offs Documented

| Decision | Alternative | Why We Chose This |
|---|---|---|
| Groq llama-3.1-8b | GPT-4o | 40× cheaper, 3× faster, sufficient accuracy for classification |
| In-memory cache | Redis | Zero infra cost for single instance; abstracted for easy swap |
| Keyword rules | Second ML classifier | Rules are debuggable and explainable; ML adds complexity without clear accuracy win |
| MD5 cache key | Semantic similarity | MD5 is O(1); semantic search adds 10-50ms and a vector DB dependency |
| 2,000 char truncation | Full body | Injection protection + cost control; 2,000 chars is sufficient for classification |

---

## What Would Change in Production

1. **Redis** for cache (multi-instance support)
2. **Self-hosted Ollama** for PII-sensitive data (no external API calls after redaction)
3. **A/B testing framework** to measure rule-based vs LLM accuracy on labelled data
4. **Feedback loop** — agent marks triage decisions correct/incorrect → retraining data
5. **Rate limiting** per customer to prevent abuse of the triage endpoint
