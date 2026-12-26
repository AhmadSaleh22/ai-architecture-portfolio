# OCR experiment (tesseract 5.3.4)

Scanned lease-to-own contract (synthetic: 200 dpi, speckles, blur, JPEG). Character error rate (CER) after Arabic normalization.

| Image | Language | Page mode | CER | Seconds |
|---|---|---|---|---|
| raw | ara | psm 4 | 13.8% | 1.2 |
| raw | ara | psm 6 | 15.6% | 1.2 |
| raw | ara+eng | psm 4 | 30.9% | 1.6 |
| raw | ara+eng | psm 6 | 23.3% | 1.7 |
| median filter | ara | psm 4 | 7.2% | 1.1 |
| median filter | ara | psm 6 | 6.9% | 1.2 |
| median filter | ara+eng | psm 4 | 11.8% | 1.8 |
| median filter | ara+eng | psm 6 | 11.8% | 1.7 |
| median filter + threshold | ara | psm 4 | 4.2% | 0.8 |
| median filter + threshold | ara | psm 6 | 9.6% | 0.8 |
| median filter + threshold | ara+eng | psm 4 | 6.4% | 1.3 |
| median filter + threshold | ara+eng | psm 6 | 11.8% | 1.2 |

Best: median filter + threshold, ara, psm 4: CER 4.2%. Used in `hesal_poc/parse.py`.

Scanned statement (9 rows): running balances read correctly.

| Method | Balances correct |
|---|---|
| Whole page, ara+eng | 1/9 |
| Table cells one by one (digits model for amounts, Arabic for descriptions) | 9/9 |
