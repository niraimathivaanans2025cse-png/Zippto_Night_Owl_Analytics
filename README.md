# Zippto Night Owl Analytics (00:00–04:00 IST)

End-to-end data cleaning, SQL warehouse verification, and interactive AI-powered decision web app answering Zippto's **CFO vs. Growth** debate across **340,249 raw order rows**, **4 cities**, **16 weeks**, and a **42,000-user randomized free-delivery experiment**.

---

## Executive Verdict: CFO vs. Growth

- **CFO is right on today's P&L:** Over the 8 operating weeks since launch (`28 Sep 2026 – 22 Nov 2026`, 56 operating nights), Night Owl generated **-₹631,513.43** net contribution (**-₹21.52/order** vs. **+₹97.17/order** during the day). Variable unit economics before fixed store overhead are actually positive (**+₹48.71/order**), but **₹2,060,800** in fixed night store costs (`16 stores × 56 nights × ₹2,300`) pulls total margins negative.
- **Growth is right on night loyalty — wrong on blanket free delivery & halo:** Night buyers repeat strongly (**85.72%**, `7,687 / 8,968` customers), and waiving the ₹25 delivery fee lifted night orders per assigned user by **+14.85%** (`0.7467` vs. `0.6501`, Welch `p = 1.66e-10`). However:
  1. **Zero daytime habit spillover:** Free-delivery users placed `3.4539` day orders vs. `3.4213` in control (`+0.95%`, `p = 0.2752` — not statistically significant).
  2. **Subsidy destroys margin:** Waiving ₹25 cut per-order contribution before store cost from **₹61.99** (`control`) to **₹37.26** (`free_delivery`), reducing total variable contribution by **₹255,349 (-30.3%)**.
- **Recommended Action Plan:**
  1. **End blanket free night delivery** (or gate free delivery to high-AOV baskets, e.g. `≥ ₹600`). At ₹25 delivery fee, store break-even drops from ~47 to **~37 orders/store/night**, making **Bengaluru (`45.0/store/night`)** and **Mumbai (`40.1/store/night`)** profitable immediately.
  2. **Consolidate or pause Gurugram & Hyderabad nights:** Both average `~23 orders/store/night` and drive **83.8% (-₹529,276)** of total night losses.
  3. **Review the `03:00–04:00 IST` tail hour**, which contributes only **10.1%** (`2,963`) of night orders.

---

## The 12 Business Questions — Verified Answers

| # | Business Question | Answer |
|---:|---|---|
| 1 | Cleaned delivered orders (all 16 weeks) | **316,981** |
| 2 | Net GMV by city since launch (ranked) | **1. Bengaluru:** ₹32,123,771.74 · **2. Mumbai:** ₹29,164,027.49 · **3. Gurugram:** ₹17,017,372.66 · **4. Hyderabad:** ₹16,815,852.52 |
| 3 | Night orders as % of delivered orders since launch | **16.89%** (`29,343` of `173,726`) |
| 4 | Average GMV (AOV) per night / day order since launch | **Night:** ₹475.08 · **Day:** ₹575.30 |
| 5 | On-time delivery % (night / day) since launch | **Night:** 80.31% · **Day:** 66.58% |
| 6 | Contribution margin per order (night / day) since launch | **Night:** -₹21.52 · **Day:** +₹97.17 |
| 7 | City with most negative CM per night order | **Hyderabad** (-₹52.14 per night order) |
| 8 | Night repeat rate (customers with 2+ night orders) | **85.72%** (`7,687` of `8,968` night customers) |
| 9 | Refunded GMV as % of GMV (night / day) since launch | **Night:** 2.72% · **Day:** 1.81% |
| 10 | Duplicate order rows removed | **3,702** (`340,249` raw − `336,547` unique `order_id`) |
| 11 | Raw rows with UTC-stamped timestamps (`Z`) | **102,224** (`30.04%`, all from `legacy_pos`) |
| 12 | Experiment night orders/user & % lift | **Free delivery:** 0.7467 · **Control:** 0.6501 · **Lift:** **+14.85%** (`p = 1.66e-10`) |

---

## Project Architecture

```text
Zippto_Night_Owl_Analytics/
├── data/
│   └── raw/                             # Raw CSV/JSON dataset files (gitignored)
├── src/
│   ├── analyze.py                       # ETL, SQLite warehouse builder, SQL verifier & chart exporter
│   └── app.py                           # Interactive Streamlit + Plotly + AI Analyst web app
├── sql/
│   └── queries.sql                      # 12 auditable SQL queries verified against SQLite
├── outputs/
│   ├── answer_table.csv                 # Official 12 answers paired with exact SQL queries
│   ├── analysis_metadata.json           # Full KPIs, quality audit, sensitivity & experiment stats
│   └── charts/                          # Publication-ready PNG charts
├── README.md
├── requirements.txt
└── .gitignore
```

---

## Quickstart — Command Line to Run

### 1. Install Dependencies
```bash
pip install -r requirements.txt
```

### 2. Place Raw Dataset (or Download Automatically)
Download and extract the dataset into `data/raw/`, **or** let the pipeline download it automatically:
```bash
python src/analyze.py --download
```
If the dataset is already in `data/raw/`:
```bash
python src/analyze.py
```
> **Windows Anaconda Tip:** If `python` points to the Windows Store stub, run via `C:\Anaconda3\python.exe src\analyze.py`.

### 3. Launch the Interactive AI Web App
```bash
streamlit run src/app.py
```
> **Windows Anaconda Tip:** `C:\Anaconda3\python.exe -m streamlit run src\app.py`

### Web App Features
1. **12 Business Questions & Audit Table:** Downloadable CSV/JSON deliverables and data-cleaning audit.
2. **CFO vs. Growth Deep Dive:** Interactive Plotly waterfalls, store break-even charts, statistical tests, and hourly/weekly curves.
3. **Profit & Strategy Simulator ("What-If Engine"):** Model city closures, dark-store hub consolidation, operating-hour cuts, and delivery-fee changes in real time.
4. **AI Analyst Copilot & Executive Memo Generator:** Grounded offline Q&A + one-click Markdown Executive Memo download (with optional Gemini / OpenAI API key support).
5. **Live SQL Explorer:** Inspect and execute all 12 queries in `sql/queries.sql` live against `outputs/zippto_analytics.db`.

---

## Data Quality & Methodology Notes

- **Timezone Normalization:** `102,224` `legacy_pos` timestamps ending in `Z` are converted from UTC to `Asia/Kolkata` (`IST`); `238,025` `app` timestamps are already `IST`.
- **Deduplication:** `3,702` duplicate `order_id` rows removed (`app` preferred over `legacy_pos`).
- **Test & City Cleaning:** `900` unique `is_test` QA orders removed (`917` raw rows); `13` messy city variants (`BLR`, `Bombay`, `bengaluru `, etc.) standardized to `4` canonical cities via `stores.csv`.
- **Operating Night Boundary:** Delivered orders run exactly 16 weeks (`2026-08-03` to `2026-11-22`). `36` post-midnight `REFUNDED` rows (`-R`) spill into `2026-11-23 00:00–05:03 IST`; night store fixed costs are computed over the **56 actual operating nights** (`16 stores × 56 nights × ₹2,300 = ₹2,060,800`).

