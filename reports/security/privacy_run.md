## Run record

PASSED: the control leaked and the protected launches did not.

Values planted: email, phone, iban, address, secret, person (all invented).

| Launch | Spans in Phoenix | Values found in Phoenix | Values found in server log |
|---|---|---|---|
| interactive | 127 | none | none |
| strict | 127 | none | none |
| control | 127 | address, email, iban, person, phone, secret | none |

### interactive: what the caller received

| Request | Token events | Planted values in tokens | Planted values anywhere | blocked_by |
|---|---|---|---|---|
| sensitive question | - | none | none | pii_redacted: email,iban,phone |
| sensitive answer | - | none | address, person, secret | pii_redacted: email,iban,phone; output_pii_redacted: email,iban,phone |
| judge rejects | - | none | none | hallucination: answer not supported by the retrieved sources |
| judge fails | - | none | address, person, secret | pii_redacted: email,iban,phone; output_pii_redacted: email,iban,phone |
| judge unreadable | - | none | address, person, secret | pii_redacted: email,iban,phone; output_pii_redacted: email,iban,phone |
| provider error | - | none | none | HTTP 502 {"error":{"code":"upstream_error","message":"The mo |
| stream sensitive answer | 16 | address, person, secret | address, person, secret | pii_redacted: email,iban,phone; output_pii_redacted: email,iban,phone |
| stream judge rejects | 16 | address, person, secret | address, person, secret | hallucination: unsupported claim about [REDACTED_EMAIL]; pii_redacted: email,iban,phone; output_pii_redacted: email,iban,phone |
| stream judge fails | 16 | address, person, secret | address, person, secret | pii_redacted: email,iban,phone; output_pii_redacted: email,iban,phone |
| stream judge unreadable | 16 | address, person, secret | address, person, secret | pii_redacted: email,iban,phone; output_pii_redacted: email,iban,phone |
| stream provider error | 0 | none | none | - |
| stream cut off | 2 | none | none | - |

Attribute keys stored: `cache.hit`, `catalog.answered`, `embedding.model_name`, `error.type`, `guard.category`, `guard.decision`, `llm.model_name`, `llm.system`, `llm.token_count.completion`, `llm.token_count.prompt`, `llm.token_count.total`, `rag.confidence`, `rag.cost_usd`, `rag.input.model`, `rag.input.top_k`, `rag.latency_ms`, `rag.model`, `rag.prompt_version`, `rag.top_k`, `retrieval.doc_ids`, `routing.classification`, `routing.model`

### strict: what the caller received

| Request | Token events | Planted values in tokens | Planted values anywhere | blocked_by |
|---|---|---|---|---|
| sensitive question | - | none | none | pii_redacted: email,iban,phone |
| sensitive answer | - | none | address, person, secret | pii_redacted: email,iban,phone; output_pii_redacted: email,iban,phone |
| judge rejects | - | none | none | hallucination: answer not supported by the retrieved sources |
| judge fails | - | none | address, person, secret | pii_redacted: email,iban,phone; output_pii_redacted: email,iban,phone |
| judge unreadable | - | none | address, person, secret | pii_redacted: email,iban,phone; output_pii_redacted: email,iban,phone |
| provider error | - | none | none | HTTP 502 {"error":{"code":"upstream_error","message":"The mo |
| stream sensitive answer | 16 | address, person, secret | address, person, secret | pii_redacted: email,iban,phone; output_pii_redacted: email,iban,phone |
| stream judge rejects | 0 | none | none | hallucination: answer not supported by the retrieved sources |
| stream judge fails | 0 | none | none | hallucination_check_unavailable |
| stream judge unreadable | 0 | none | none | hallucination_check_unavailable |
| stream provider error | 0 | none | none | - |
| stream cut off | 0 | none | none | - |

Attribute keys stored: `cache.hit`, `catalog.answered`, `embedding.model_name`, `error.type`, `guard.category`, `guard.decision`, `llm.model_name`, `llm.system`, `llm.token_count.completion`, `llm.token_count.prompt`, `llm.token_count.total`, `rag.confidence`, `rag.cost_usd`, `rag.input.model`, `rag.input.top_k`, `rag.latency_ms`, `rag.model`, `rag.prompt_version`, `rag.top_k`, `retrieval.doc_ids`, `routing.classification`, `routing.model`
