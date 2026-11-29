# LFM3-Omni-2B vs Qwen3.5-2B (both MLX 4-bit) on a MacBook Air M2, 8 GB

Run 2026-11-28/29 with `mlx-vlm` 0.8.1, prefix caching off, temperature 0, no thinking mode.
Speed for both was measured first on a freshly started server after the Mac had been idle.

| Area | LFM3-Omni-2B | Qwen3.5-2B | Edge |
|---|---|---|---|
| Reasoning, answer only (56 Qs) | 32/56 | **36/56** | Qwen |
| Reasoning, step by step (56 Qs) | 50/56 | **53/56** | Qwen |
| Reasoning, step-by-step time | **2.4 min** (5.5K output tokens) | 14.3 min (24.7K tokens) | LFM3, ~6x faster |
| Long document QA, Sherlock (22 Qs) | 15/22 | 15/22 | tie |
| Long document time per question | **81 s** | 135 s | LFM3 |
| Tool calling (17 tasks) | 15/17 | 15/17 | tie |
| Invoice OCR, all 44 invoices | 48.6% scanned / 59.0% digital fields | **not measured**: server ran out of memory on invoice 5 | LFM3 (only one that completed) |
| Invoice OCR, the 4 invoices both finished | 19/32 fields, ~17 s each | 18/32 fields, ~35 s each | tie on accuracy, LFM3 2x faster |
| Generation speed | 64-68 tok/s | 63-69 tok/s | tie |
| Prompt reading at ~8K tokens | 487 tok/s | 508 tok/s | tie |
| 4 requests at once, total | **145 tok/s** | 66 tok/s | LFM3, 2.2x |
| Peak memory at ~8K-token prompt | **2.9 GB** | 3.3 GB | LFM3 |
| Speech input | yes (0.41 s for a 3.5 s clip) | not supported by this server | LFM3 |

## Reasoning by subject (step by step)

| Subject | LFM3 | Qwen3.5 |
|---|---|---|
| Maths | 12/12 | 12/12 |
| Physics | 11/11 | 11/11 |
| Chemistry | 10/12 | 12/12 |
| Philosophy | 11/12 | 11/12 |
| Logic & puzzles | 6/9 | 7/9 |

## Notable behaviour

- Qwen answered "Yes, 91 is a prime number" in a quick check (91 = 7 x 13); LFM3 answered correctly.
- Tools: Qwen made both parallel weather calls and answered "capital of Japan" without a tool (LFM3 missed both);
  LFM3 resolved "next Friday" correctly and completed the search-then-book chain (Qwen picked the wrong date and
  stopped to ask before booking).
- Long documents: both found facts across 34K tokens well; both struggled to add numbers from the text and to
  link aliases. LFM3 invented an answer once ("emerald snake ring"); Qwen once answered "ring" for "photograph".
- Invoice OCR (LFM3): good on invoice number (82% scanned) and vendor (77%), weak on amounts (grand total 41%
  scanned, total GST 10%); often copies one number into several amount fields. Not ready for unattended use.

## Caveats

- Small test sets (56 / 22 / 17 / 44 items): a 2-3 point difference is within noise.
- Scoring is automatic; several scorer bugs were found and fixed during the run, and all saved answers were
  re-scored with the final scorers.
- The Qwen OCR run crashed (server out of memory); its partial file is kept as
  `results/qwen35_ocr_CRASHED_incomplete.json` and is not a measure of Qwen's accuracy.
- The invoice ground truth was produced with model help; one GT date had a non-ISO format.
