# VELTRIX: from project to product

Written 2026-11-08. This is a plan with hypotheses to test, not a promise of revenue. Most side products earn
little; the way to avoid wasting months is to test demand cheaply before building more.

## 1. What you actually have

**Real and valuable**
- A voice-first assistant that runs locally: Whisper STT, Kokoro TTS with 38 distinct voices, CUDA.
- A trust layer almost nobody ships: a Runtime Guard, deterministic evaluators, failure-pattern analysis and
  human-approved improvements. It catches unsupported claims before they reach the user.
- Persistent semantic memory (real embeddings, per agent) and background research routines.
- A distinctive, polished interface.

**Not sellable yet**
- No accounts, no tenant isolation, no billing, no rate limits. Anyone who reaches the port can use it.
- The answer quality is capped by a 3B local model. Customers judge the product by answer quality.
- 38 agents is a feature list, not a benefit. Nobody pays for "38 agents".

## 2. What people pay for

| Path | Who pays | Speed to first money | Honest take |
|---|---|---|---|
| **Freelance / contract AI engineering** using VELTRIX as proof | Companies | Fastest (weeks) | Highest-probability income for a solo developer. Do this in parallel. |
| **Hosted briefing assistant** (recommended product) | Individual professionals | Slow, uncertain | Best fit for the assets. Needs validation. |
| Private self-hosted app, one-off licence | Privacy-minded power users | Medium | Small market; heavy install and support burden (Docker, GPU). |
| Agent QA / governance tooling | Engineering teams | Slow | Real gap, but Langfuse, LangSmith and Braintrust are crowded; long sales cycle. |

## 3. Recommended product (hypothesis): daily voice briefings you can trust

**For** solo founders, consultants and analysts who track a few topics (markets, competitors, geopolitics, tech)
and do not want to paste confidential notes into a public chatbot.

**It does:** researches the topics you choose on a schedule, writes a short briefing with sources, and reads it to
you in a consistent voice. It remembers what you care about. Every claim passes the Runtime Guard; unsupported
claims are flagged instead of stated.

**Why it can win:** private memory, voice delivery, and a visible "why you can trust this" layer. These are the
parts you already built and generic chatbots do not offer.

**Requirements that come from this choice**
- Citations on every factual claim (the search gateway exists; outputs must carry the links).
- A clear "not financial or legal advice" notice and an audit trail (the trace store already exists).
- A better model than 3B for paying users (see section 4).

## 4. Pricing and unit economics

Do not guess margins. Measure them: Langfuse already records tokens per run. For one briefing, compute
`tokens x price per token + TTS compute`, then price at **at least 5-10x** that cost.

Starting point to test (not final):
- **Free:** 3 briefings a week, browser voice, 1 topic. Costs you almost nothing and makes the demo shareable.
- **Pro (about $12-20 a month):** daily briefings, unlimited topics, Kokoro voices, long-term memory.
- **Bring-your-own-key option:** users supply their own model API key or local endpoint. This removes your
  inference cost and lets privacy-minded users self-serve.

The model for paid users should be a hosted open-weight model on a pay-per-use host. Verify current prices
before fixing the plan; they change often.

## 5. Taking payments from India

Stripe has historically been limited for Indian businesses; confirm its current status for you. Realistic options:

| Provider | Why | Watch out |
|---|---|---|
| **Lemon Squeezy / Polar** (merchant of record) | Handles global tax and VAT for you; simple for software subscriptions | Fees are higher; payout rules apply |
| **Razorpay** | Strong for INR and UPI; good Indian coverage | You handle international tax; need business setup |
| Paddle | Merchant of record, mature | Approval process |
| Gumroad | Fastest to start, one-off licences | Fees; limited subscription control |

The billing code will be provider-neutral (a `plans` table, usage counters, and a webhook handler per provider), so
this choice can wait until you have users.

## 6. Prove demand before building more

1. **Landing page + waitlist** (free to host). One sentence, a 30-second screen recording of a briefing, an
   email field. Include the price you intend to charge.
2. **Ten conversations** with people matching the "for" line above. Ask what they do today and what it costs them.
3. **Ask for money early:** a refundable pre-order or a paid pilot.
4. **Go / no-go rule:** about 100 waitlist signups or 5 paid pre-orders within three weeks of posting where your
   audience is (r/LocalLLaMA, Hacker News Show HN, X, LinkedIn, Indian dev communities). Below that, change the
   audience or the promise before adding features.
5. Keep the code open under a permissive licence for credibility; sell the hosted service, support and premium
   voices (open core).

## 7. What must be built to sell it (in order)

1. **Accounts and auth**: register, login, tokens, a global gate with `AUTH_MODE` (off locally, required when hosted).
2. **Tenant isolation**: every session, memory, task and trace owned by a user, with tests proving no cross-user reads.
3. **Usage metering and plan limits**, plus rate limiting and abuse protection on every public route.
4. **Safe public demo mode**: anonymous, capped, no write access to anything shared.
5. **Billing**: plans, checkout, webhooks, a customer portal link, a dunning email.
6. **Onboarding**: first-run topic picker so the first briefing lands in under two minutes.
7. **Trust and legal**: privacy policy, terms, data export and deletion, the disclaimers above.
8. **Reliability**: uptime monitoring, error tracking, backups, a status page.
9. **Free-tier deployment**: static front end on Cloudflare Pages, API on one container, Postgres on a free tier.

## 8. Risks

- **Model quality** is the biggest product risk. Test briefings against a stronger hosted model early.
- **Wrong or stale information** in markets or geopolitics can hurt users; citations, the guard and disclaimers are not optional.
- **Inference cost** can exceed revenue on heavy users; plan limits and BYO-key protect margin.
- **Free-tier terms change**; keep the stack portable (plain Docker, environment variables).
- **Distribution** is harder than building. Budget as much time for finding users as for code.

## 9. Decisions needed from you

1. Do you want to pursue the briefing product above, or a different audience?
2. Which payment route fits your situation (section 5)?
3. Free-forever open core with a hosted paid tier, or fully closed?
4. How many hours a week can you give to talking to users, not just coding?
