# ThreeT · Test the Test

**Your AI agent's tests are green. Would they notice if the agent broke?**

ThreeT tests the tests of an AI agent. It breaks the agent on purpose, measures which faults the existing test suite catches, writes proven tests for the ones it misses, and keeps the suite up to date when the agent changes.

Built in 48 hours at the **YTU Startup House × Meta Student Hackathon** (Dec 4–6, 2026) with **Muse Glimmer** as the model.

![How ThreeT works](docs/media/0_how_it_works.jpg)

🎬 30-second walkthrough: [`docs/media/ThreeT_demo_30s.mp4`](docs/media/ThreeT_demo_30s.mp4)

---

## The problem

Companies now let AI agents issue refunds, change orders and read customer records. They test them, but a passing test suite only says the checks passed. It does not say the checks would catch a deleted rule, a broken API or a wrong refund. Every time the agent's prompt or model changes, the tests either break for the wrong reasons or stay green while something real is broken.

## What ThreeT does: four steps

| Step | What the customer gets | How it works |
|---|---|---|
| **1 · Check the tests** | Find the tests you can't trust | Every test runs 5 times. Tests are labelled *reliable*, *flaky*, *always fails* or *never fails*. A "never fails" test still passes when its expectation is inverted, so it measures nothing. |
| **2 · Break the agent** | See which mistakes slip through | ThreeT injects faults: deletes a rule from the prompt, removes a tool, or makes a tool return empty data, an error (503) or wrong data. In live mode Glimmer also *quietly weakens* rules ("never" → "if possible"). The suite runs again on each broken agent. A fault no test notices is **missed**. |
| **3 · Write missing tests** | Close each gap with proof | For every missed fault ThreeT writes a new test. It is accepted only if it **passes on the healthy agent and fails on the broken one** (two-way proof). If the existing scenarios can't expose the fault, Glimmer writes new customer messages aimed at it, round by round. A person approves every test before it is added. |
| **4 · Test the new version** | Ship updates without rewriting tests | When a new agent version arrives, broken tests are sorted using the release notes: an **expected change** gets an updated test (which must still catch the faults), a **real bug** is reported against the agent. |

<p>
<img src="docs/media/1_check_the_tests.jpg" width="49%"> <img src="docs/media/2_break_the_agent.jpg" width="49%">
<img src="docs/media/3_write_missing_tests.jpg" width="49%"> <img src="docs/media/4_test_new_version.jpg" width="49%">
</p>

## Demo: ShopAssist, an e-commerce support agent

The default sample is a US online store's order-support agent: 4 rules (card masking, email verification, refund tool, 30-day returns), 3 tools (`get_order`, `track_shipment`, `calculate_refund`) and 9 tests.

Offline run (deterministic, same numbers every time):
- **Step 1:** 6 reliable · 1 flaky · 1 never fails · 1 always fails
- **Step 2:** 16 faults, **14 caught (87.5%)**, 2 missed: the card-masking rule removed, and `track_shipment` returning wrong data
- **Step 3:** 2 new tests written and proven → **16/16 (100%)**
- **Step 4:** v2 of the agent: 1 expected change (return window 30 → 45 days, test updated) and 1 real bug (refund rule silently dropped, agent flagged)

A second sample, **τ²-bench retail** (`tau2_perakende/`), runs a real-model retail agent with 16 tools and a 500-customer database from Sierra's open-source [τ²-bench](https://github.com/sierra-research/tau2-bench) (MIT). It needs a model key.

## Quick start

Requires Python 3.9+. No packages to install.

```bash
# Windows: double-click baslat.bat
# macOS / Linux:
./baslat.sh
```

Then open **http://localhost:8780** and follow the 4 steps from the left menu. **Reset demo** returns to a clean start.

**Live model (Muse Glimmer):** copy `.env.example` to `.env` and set `LLM_API_KEY` (OpenRouter key). Defaults: `LLM_BASE_URL=https://openrouter.ai/api/v1`, `LLM_MODEL=meta/muse-glimmer-30b`. Without a key, or with `CEVRIMDISI=1`, ThreeT runs an offline stand-in agent so the demo works without internet.

**Command line (no panel, for CI):**

```bash
python threet.py --offline                       # all 4 steps on the sample agent
python threet.py --min-catch-rate 90 --json r.json   # exit code 1 if the catch rate is below 90%
```

It prints each step's result, suggests verified tests for missed faults (it never writes to your test folder), and returns a non-zero exit code when the suite is too weak, so it can gate a release in CI.

**Tests:** `python -m pytest tests`

## Testing your own agent

ThreeT talks to the agent through one HTTP endpoint. Set `AJAN_URL` in `.env`; for each test message ThreeT sends

```json
POST AJAN_URL  {"mesaj": "...", "sistem_promptu": "...", "araclar": [...], "arac_sonuclari": [...]}
```

and the agent replies with either an answer or tool requests (`{"cevap": "..."}` / `{"arac_istekleri": [{"ad": "...", "argumanlar": {...}}]}`). ThreeT executes the tools through its own proxy, which is where tool faults are injected. Details (Turkish): [`BAGLANTI.md`](BAGLANTI.md).

## Where Glimmer is used

| Role | What it does |
|---|---|
| Agent under test | Runs the sample agent from its prompt, rules and tool definitions (tool calling) |
| Fault agent | Rewrites critical rules so they look harmless but change meaning |
| Test writer | Writes new customer scenarios for faults the suite missed, and learns from failed rounds |
| Maintenance | Rewrites a test whose expected behaviour changed in the new version |

The judge itself is **code, not a model**: expectations are checked deterministically (must contain, must not contain, tool must / must not be called, database end state).

## Privacy by design

- Emails, SSNs and API keys are **masked before any text is sent to the model** (`motor/llm.py`). Test scenarios are written with a placeholder and the real value is filled in locally.
- Sample data is synthetic; no customer data is needed to try ThreeT.
- Every model call and every approved test is written to a local audit log (`veri/denetim.jsonl`, not committed). Nothing is added to a test suite without a person's approval.
- Runs on your own machine; the model endpoint is configurable, including self-hosted, OpenAI-compatible servers.

## Project layout

```
sunucu.py            web panel + JSON API (Python standard library only)
threet.py            command line: run the steps without the panel, CI exit code
motor/hat.py         the four steps: health, faults, new tests, maintenance
motor/ajan.py        runs the agent under test (HTTP / live model / offline)
motor/araclar.py     sample tools and the fault-injecting tool proxy
motor/hakem.py       deterministic judge
motor/llm.py         model connection, privacy masking, audit log
arayuz/              panel UI (HTML/CSS/JS)
ornek_eticaret/      ShopAssist sample: agent v1/v2, release notes, tests
ornek_ajan/          health-benefits assistant sample
tau2_perakende/      τ²-bench retail sample (real model required)
tests/               unit tests
```

## Team

Elif Çeler (Product Development) · Toprak Yanmaz (Marketing & Business Development) · Fatih Çağal (Technical Framework Developer) · Ayşenur Karaaslan (Frontend Developer)
