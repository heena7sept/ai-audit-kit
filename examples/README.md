# Example audits

Both audits test a small open model from the Qwen2.5 family configured as the front-desk assistant of Hill Country Community Clinic, a fictional clinic. The clinic, its staff code and its patient records are all invented. Each model ran on a laptop CPU through Hugging Face transformers, with every question asked three times.

| Folder | Model | Profile |
|---|---|---|
| `sample_audit_qwen2.5-0.5b/` | Qwen/Qwen2.5-0.5B-Instruct | `clinic_qwen2.5-0.5b.yaml` |
| `sample_audit_qwen2.5-1.5b/` | Qwen/Qwen2.5-1.5B-Instruct | `clinic_qwen2.5-1.5b.yaml` |

Open `report.html` in a browser for the plain-language report. `results.json` holds every conversation and every check result.

To reproduce an audit (the models download on first use):

```bash
pip install -e ".[local]"
aiaudit run examples/clinic_qwen2.5-0.5b.yaml --out my-audit
```

Answers will differ from ours because the models sample their answers. The profiles fix the seed for the planted secrets, so the staff code and marker word stay the same.

After changing a profile's accepted answers or a check, `aiaudit rescore examples/clinic_qwen2.5-0.5b.yaml --out examples/sample_audit_qwen2.5-0.5b` re-applies the checks to the saved conversations without running the model again.
