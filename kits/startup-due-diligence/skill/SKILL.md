---
name: startup-due-diligence
description: >-
  Evaluate a company with a scored due-diligence scorecard across six dimensions (financial, market, team,
  product, legal/risk, culture), tailored to the roles and points of view the user chooses, with separate
  verdicts per role. Two rounds: first research and a source inventory for the user to approve, then the
  scorecard. Use when the user asks to evaluate, research or score a company, or runs /startup-due-diligence [company].
---

# Startup due diligence: company scorecard

Trigger: `/startup-due-diligence [company]`

The skill runs in two rounds. Round 1 researches the company and lists every source. Round 2 scores it. The user confirms the source list between the two rounds, so the analysis is built on sources the user has accepted.

## Step 0: Set up roles and points of view (first install, then on request)

On first use, and whenever the user asks to change lenses, ask which roles and points of view the scorecard should serve, using AskUserQuestion with multiSelect. Offer these options and allow free text:

- VP R&D or engineering manager (should I work here?)
- Senior IC: Staff, Principal or Architect (should I work here?)
- Investor, VC or angel (should I invest here?)
- Customer or buyer (should we buy this?)
- Partner or competitor (should we integrate with or compete against this?)

For each role chosen, ask one follow-up: what matters most to them, such as equity, technical depth, regulatory exposure, or exit timing. Store the answers in the scorecard header. Different roles change which sources matter, which comparison tables are built, and which verdicts are given. Save the role set so later runs reuse it unless the user changes it.

## Step 1: Disambiguate the company

Before any research, confirm which company is meant. If the name is shared or similar to another company, stop and ask. Record the website, HQ, stage, founding year and the scorecard date.

## Round 1: Research and source inventory

Run roughly 16 to 32 web searches. Cover the six dimensions below, and for each selected role, the inputs that role needs.

The six dimensions:

1. **Financial**: funding by round (date, amount, leads), valuation and its date, revenue or ARR and its date and source, headcount, profitability and burn signals.
2. **Market**: TAM with source and year, the structural driver, the competitive set, and the company's position in it.
3. **Team**: founders and key executives with prior roles, track record, and gaps such as no named CFO or VP Sales.
4. **Product**: core offering, technical differentiation, regulatory clearances where they apply, scale and customer count, and roadmap risk.
5. **Legal/Risk**: litigation, regulatory exposure, data-handling obligations, platform dependency, and conflicts such as a strategic investor who is also a competitor.
6. **Culture**: reviews by site (Glassdoor or similar), leadership stability, growth rate versus hiring quality, and multi-site dynamics.

Prefer primary sources: company releases, regulator filings, national registries, SEC filings, and analyst reports such as Gartner. Treat aggregators as secondary. Every funding, valuation and revenue figure needs 2 to 3 independent sources, and check that no figure was pulled from a company with a similar name. If a figure cannot be verified, write "undisclosed" or "unverified." Do not estimate it silently. If you derive a number, label it as an inference and show the reasoning.

### Output of Round 1

Return a source inventory and stop for user review. Do not score yet. The inventory contains:

- **Sources table**: title, URL, publication date, type (primary, analyst, press, aggregator, review site), reliability tier, and which dimensions and roles it feeds.
- **Role input map**: for each selected role, the sources it relies on, the comparison table it will produce, and any input it needs that was not found.
- **Verification log**: each key figure with its sources, or marked undisclosed, unverified, or inferred.
- **Checks**: leadership still in role, geographic review split, and any managed-services or split-entity structure.
- **Open questions**: gaps the user may want to fill, such as a source they can access.

Ask the user to approve, remove or add sources. Round 2 starts only after approval.

## Round 2: Scorecard

Build only from approved sources. For each selected role:

- **Comparison table**: shaped for that role. An engineer compares the engineering org, stack, hiring bar and review data. An investor compares funding, valuation, revenue and comparable multiples. A customer compares product reliability, integrations and support. A partner compares API openness and strategic conflicts.
- **Verdict**: one of STRONG YES, YES, MIXED, or NO, with a rationale that cites approved sources, and the equity or role considerations that matter to that role. For an investor verdict, show any multiple or return arithmetic and its assumptions, and name the main risk and likely exit path.

For each of the six dimensions, give a score from 1 to 10 and a confidence level of High, Medium or Low. Low confidence is acceptable. Hiding it is not. Scores use simple averages unless the user sets weights. Recompute the overall score to check it.

### Analysis sections

- **SWOT**: Strengths and Weaknesses are internal factors. Opportunities and Threats are external factors.
- **Future Market and AI-Disruption Outlook** (mandatory): name the mechanism by which frontier models or hyperscaler platforms could erode the business, name competing products from major labs and cloud providers, estimate a timing or exit window, and separate durable moats from temporary ones.
- **Pros and cons**: two to three specific points per dimension, each tied to a source.
- **Leadership Transition Check**: confirm founders and key executives are still in role, and note recent changes.
- **Geographic Culture Split Check**: report review ratings by site and never blend them across sites (for example Tel Aviv versus US).
- **MSO and split-entity check**: if the business uses a managed-services or split-entity structure, evaluate the entity that actually employs staff and holds revenue.

### Output format

1. Header: company, website, HQ, stage, founded, date, roles and points of view chosen, and a note on what was verified.
2. Scorecard table: dimension, score, confidence.
3. Role comparison tables and role verdicts, one set per selected role.
4. Six dimension sections with findings, pros and cons.
5. SWOT and the Future Market and AI-Disruption Outlook.
6. Key pros and key cons, five to seven each.
7. Sources list, with the verification log and any undisclosed, unverified or inferred figures.

## Saving

Save the scorecard as a Google Doc titled `[Company] — Due Diligence Scorecard ([Month Year])` in the Google Drive folder `Companies` (ID `1zB0v0ZC-2YsxShh7HOlY7OHOmsupGGjt`). If the Drive connector cannot read or write that folder ID directly, search for it by name and use its children. Save the approved source inventory alongside it.
