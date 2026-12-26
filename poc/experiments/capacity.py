"""Capacity and cost sizing for Section C. Every input is listed with its source;
change an assumption and re-run.

    python experiments/capacity.py
"""
GiB = 1024 ** 3

A = {  # assumption: (value, source)
    "employees": (5_000, "assumed for the first year in KSA"),
    "questions_per_employee_month": (30, "assumed (framing)"),
    "peak_day_factor": (5, "assumed: salary day is 5x an average day"),
    "peak_hour_share": (0.15, "assumed: 15% of the peak day's questions in its busiest hour"),
    "prompt_tokens": (2_500, "PoC budget for a 4,096-token model; replace with the measured mean"),
    "output_tokens": (200, "assumed: at most four sentences"),
    "params": (7.6e9, "Qwen2.5-7B-Instruct, about 7.6B parameters"),
    "layers": (28, "Qwen2.5 7B config.json"),
    "kv_heads": (4, "Qwen2.5 7B config.json (grouped-query attention)"),
    "head_dim": (128, "3584 hidden / 28 heads"),
    "l4_mem_gb": (24, "NVIDIA L4 datasheet"),
    "l4_bw_gbs": (300, "NVIDIA L4 datasheet"),
    "l4_bf16_tflops": (121, "NVIDIA L4 datasheet, 242 with sparsity, halved"),
    "l4_fp8_tflops": (242, "NVIDIA L4 datasheet, 485 with sparsity, halved"),
    "mfu": (0.40, "assumed share of peak compute reached in prefill"),
    "vllm_mem_share": (0.90, "vLLM gpu_memory_utilization default"),
    "overhead_gb": (1.5, "assumed: activations, CUDA graphs, embedding model"),
    "price_l4_hour": (1.366, "g2-standard-8, me-central2, on demand (gcloud-compute.com, SpareCores, Dec 2026)"),
}
v = {k: x[0] for k, x in A.items()}


def kv_bytes_per_token(layers, kv_heads, head_dim, bytes_per_value):
    return 2 * layers * kv_heads * head_dim * bytes_per_value      # K and V


def main():
    month_q = v["employees"] * v["questions_per_employee_month"]
    peak_qps = month_q / 30 * v["peak_day_factor"] * v["peak_hour_share"] / 3600
    rows = []
    for name, wbytes, tflops in (("bf16", 2, v["l4_bf16_tflops"]), ("fp8", 1, v["l4_fp8_tflops"])):
        weights_gb = v["params"] * wbytes / 1e9
        prefill_flops = 2 * v["params"] * v["prompt_tokens"]
        prefill_s = prefill_flops / (tflops * 1e12 * v["mfu"])
        steps_per_s = v["l4_bw_gbs"] / weights_gb                    # decode is memory-bound
        kv_tok = kv_bytes_per_token(v["layers"], v["kv_heads"], v["head_dim"], wbytes)
        kv_space = v["l4_mem_gb"] * v["vllm_mem_share"] - weights_gb - v["overhead_gb"]
        kv_tokens = kv_space * 1e9 / kv_tok
        seq_tokens = v["prompt_tokens"] + v["output_tokens"]
        max_seqs = kv_tokens / seq_tokens
        answer_s = prefill_s + v["output_tokens"] / steps_per_s     # one stream, no queueing
        concurrency = peak_qps * answer_s
        prefill_load = peak_qps * prefill_s                           # share of one GPU spent on prefill
        rows.append((name, weights_gb, kv_tok / 1024, kv_tokens, max_seqs, prefill_s, steps_per_s, answer_s, concurrency, prefill_load))
    allam_kv = kv_bytes_per_token(32, 32, 128, 2)  # if ALLaM-7B follows the Llama-2 7B shape: to verify

    print(f"Questions a month: {month_q:,.0f}; peak {peak_qps:.2f} questions/s")
    print("| Weights | Weights GB | KV per token | KV room (tokens) | Sequences of "
          f"{v['prompt_tokens'] + v['output_tokens']} tokens | Prefill s | Decode tokens/s per stream | Answer s | Peak concurrency | Prefill load at peak |")
    print("|---|---|---|---|---|---|---|---|---|---|")
    for n, w, kvk, kvt, ms, ps, sps, ans, conc, load in rows:
        print(f"| {n} | {w:.1f} | {kvk:.0f} KiB | {kvt:,.0f} | {ms:.0f} | {ps:.2f} | {sps:.0f} | {ans:.1f} | {conc:.1f} | {load:.0%} |")
    print(f"\nKV per token if a model has no grouped-query attention (Llama-2 7B shape, bf16): {allam_kv / 1024:.0f} KiB, "
          f"{allam_kv / rows[0][2] / 1024:.0f}x Qwen2.5-7B.")
    gpu_month = 2 * v["price_l4_hour"] * 730
    print(f"\nTwo L4 nodes (one per zone), on demand: ${gpu_month:,.0f} a month = ${gpu_month / v['employees']:.2f} per employee.")
    print("\nSources:")
    for k, (val, src) in A.items():
        print(f"  {k} = {val}: {src}")


if __name__ == "__main__":
    main()
