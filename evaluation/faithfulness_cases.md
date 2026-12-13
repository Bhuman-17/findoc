# Faithfulness cases below 0.8 (FINAL RUN step 3a)

Source: `2b-run2-cut097` per-case judge scores (dev split). Classified by code (scripts/evaluation/classify_faithfulness.py), no model call.

| Class | Meaning | Cases |
|---|---|---|
| (i) | judge could not see the supporting text (numbers are on the cited page) | 9 |
| (ii) | claim or number with no support in the cited pages / SQL rows | 0 |
| (iii) | could not find / refusal | 0 |
| (iv) | other (no checkable numbers; wording or completeness) | 4 |

| Case | Route | Faithfulness | Class | Numbers not on cited pages | Judge note (start) |
|---|---|---|---|---|---|
| P03 | CHAT | 0.00 | (iv) | — | The provided answer does not address the question about geographic diversification for portfolios above $50M and supplies no supporting evidence. No r |
| P09 | CHAT | 0.00 | (iv) | — | The provided answer does not address the question about AML/KYC screening log retention and presents capability/identity statements without supporting |
| P12 | CHAT | 0.00 | (iv) | — | No supporting evidence was provided [S1]. The assistant's reply did not state any required composite ESG score (it only offered a greeting and service |
| H01 | HYBRID | 0.45 | (i) | — | The answer correctly raises that human review/escalation is required when policy limits are breached (S1 and S4 support mandatory review/escalation tr |
| H02 | HYBRID | 0.25 | (i) | — | What is supported: the portfolios list (7 rows) is present in the provided SQL snapshot [D1], and the policy statements that escalation_flag = TRUE re |
| H03 | HYBRID | 0.60 | (i) | — | Summary of evaluation: The core answer ('Human review required' and that escalation flags cannot be overridden by the AI) is supported by the policy t |
| H04 | HYBRID | 0.40 | (i) | — | Relevance is high because the answer attempts the requested comparison and lists holdings from the supplied D1 data. Faithfulness is limited because s |
| H05 | HYBRID | 0.30 | (i) | — | Supported elements: The answer correctly lists the three rows from the supplied asset_risk_logs snapshot [D1]. The mapping of risk_score -> risk_level |
| H06 | HYBRID | 0.50 | (i) | — | The core conclusion — that any asset record with escalation_flag = TRUE requires mandatory human analyst review — is supported by the Investment Risk  |
| H09 | HYBRID | 0.35 | (i) | — | Supported: The answer correctly identifies the Emerging Market ETF row in [D1] showing risk_score = 78 (>70) and escalation_flag = True. Policy text i |
| H10 | HYBRID | 0.00 | (i) | — | LLM judge unavailable: Expecting ',' delimiter: line 17 column 1146 (char 2995) |
| J10 | RAG | 0.00 | (i) | — | LLM judge unavailable: Invalid control character at: line 9 column 659 (char 1111) |
| J20 | CHAT | 0.00 | (iv) | — | No supporting evidence was provided. The answer does not respond to the question about the frequency and responsible party for the System Integrity Re |
