# 0002. Where the LLM runs

Status: accepted
Date: 2026-12-12

## Context

The assistant reads employees' bank statements, savings and questions. Hesal's fixed rule: employee data stays in KSA, including what is sent to the LLM (P3). Three things push the same way:

- **PDPL.** A prompt with personal data sent to a model abroad can count as a cross-border transfer ([Stratify](https://thestratify.ai/blog/allam-microsoft-foundry-saudi-enterprise-architecture), [Altivate](https://www.altivate.com/blog/enterprise-ai-saudi-data-rules-pdpl/)). SDAIA's draft amendments (October 2026) would add a duty to store personal data in the Kingdom ([Clyde & Co](https://www.clydeco.com/en/insights/2026/10/sdaia-publishes-draft-amendments-to-the-pdpl)). Still a draft.
- **The partner bank.** It holds the savings and is SAMA-regulated. SAMA's cyber security framework expects cloud services inside KSA unless SAMA approves (paraphrased by [INVISOM](https://www.invisom.com/insights/data-residency-sovereign-cloud-ai-saudi-uae/); to check against the rulebook and with the bank).
- **Arabic.** Statements, contracts and most questions are in Arabic.

What exists in KSA (checked 12 Dec 2026; secondary sources unless marked):

| Option | Status |
|---|---|
| Vertex AI, Dammam (me-central2) | Embeddings in region; no Gemini regional endpoint (INVISOM, Sep 2026) |
| Azure, Saudi Arabia East | Announced for November 2026; not confirmed live (Altivate, 19 Nov 2026) |
| AWS Bedrock, Saudi region | Planned for December 2026; not live when checked (Altivate) |
| Oracle OCI Generative AI, Riyadh | Listed with local processing for some models (vendor docs via Altivate; to verify) |
| GPU VMs, Google Cloud me-central2 | NVIDIA L4 in zones a and c; RTX PRO 6000 in zone a ([Google docs](https://docs.cloud.google.com/compute/docs/regions-zones/gpu-regions-zones)) |

Open models that read Arabic: ALLaM-7B-Instruct (Arabic and English, 4,096-token context; [model card](https://huggingface.co/ALLaM-AI/ALLaM-7B-Instruct-preview)), Jais 2 8B and Fanar 1 9B ([Webify](https://www.webify.ai/news/saudi-pdpl-data-residency-draft-ai)), and multilingual models such as Qwen2.5-7B-Instruct (Arabic quality to measure). A 7B model in bf16 is about 14 GB of weights (7B × 2 bytes), so it fits on one 24 GB L4.

## Options

| | A. Open model on our GPUs in KSA | B. Managed endpoint in KSA | C. API abroad, names removed |
|---|---|---|---|
| Prompts stay in KSA | Yes | Yes, if in-region processing is confirmed in writing | No: spending and savings are personal even without names |
| Available today | Yes (L4 in me-central2) | Oracle Riyadh only, to verify; Azure and AWS not confirmed | Yes |
| Who runs it | Us: vLLM, upgrades, on-call | The provider | The provider |
| Arabic quality | 7B open models: to measure on our golden set | Depends on the models offered | Strongest |
| Cost | Fixed GPU hours, used or not (Section C) | Per token | Per token |

## Decision

A. We will run an open Arabic-capable model with vLLM on L4 GPUs in me-central2, behind our LLM gateway, because it is the only option confirmed today that keeps prompts in KSA, and a 7B model fits on one L4.

The model is chosen by the golden set in the PoC (ALLaM-7B-Instruct against Qwen2.5-7B-Instruct), then pinned to an exact version.

C breaks the data rule. B is the better deal once it is real, and the gateway lets us switch with a config change.

## Consequences

- We run GPUs: one L4 in each of two zones, so losing a zone doesn't stop the assistant. Capacity and cost: Section C.
- We pay for GPU hours at night when few people ask anything. Statement processing uses the quiet hours.
- A 7B model is weaker than frontier models. P1 (code calculates) and P4 (answer from the documents or say "I don't know") carry most of the accuracy, not the model.
- ALLaM's 4,096-token context has to hold the question, the retrieved passages and the chat history. History compaction (Section C) is needed.
- ALLaM's licence: the model card header says Apache 2.0, but its description points to a LICENSE file. Check before use.

## If the LLM is down

- Salaries, savings and requests don't use the LLM and keep working.
- Questions: the assistant shows the best matching passages from Hesal's documents with links, labelled "Search results", instead of a written answer.
- Own numbers (savings, eligibility): shown straight from the core API.
- Statements: uploads are queued; the employee sees "Processing" until the LLM is back.

## Revisit if

- A managed endpoint in KSA confirms in-region processing in writing, scores at least as well on our golden set, and costs less per month than our GPUs.
- GPU use stays under 20% for a month (a per-token endpoint would likely cost less).
