---
name: Add a model
about: Propose a new declarative model YAML specification for Crucible
title: "[Model] <display_name>"
labels: model
---

## Model Details
- **Proposed `models/<id>.yaml` ID:**
- **Upstream Hugging Face repo & artifact filename:**
- **Architecture (`dense` / `moe`), total & active parameters, quantization:**
- **Upstream license:**

## Serving & Reasoning Configuration
- **Tested backend (`lmstudio` / `llamacpp` / `vllm` / `ollama` / `openai_compat`):**
- **Reasoning toggle (`chat_template_kwargs` / `reasoning_effort` / `prompt_switch` / `none`):**
- **Recommended sampling parameters (cite model card):**
- [ ] Confirmed `api_key_env` contains only an environment variable name (or `null`), never a secret
