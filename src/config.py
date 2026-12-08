"""Application settings loaded from environment variables."""

from typing import Literal

from dotenv import load_dotenv
from pydantic import field_validator
from pydantic_settings import BaseSettings

# Load .env into os.environ early so libraries that read environment
# variables directly — RAGAS's internal OpenAI() client, the openai
# SDK's base-URL discovery, anything bypassing Settings — see the
# project's keys without needing a manual `set -a; source .env` step.
# pydantic-settings populates Settings from .env but does NOT export
# back to the environment, so callers that don't go through Settings
# would otherwise be blind to the .env values.
#
# override=False (the default) — already-set env vars win, so the
# explicit `set -a; source .env` workflow keeps working during the
# transition.
load_dotenv()


class Settings(BaseSettings):
    """Central configuration — all values come from .env or the environment."""

    model_config = {"env_file": ".env", "env_file_encoding": "utf-8"}

    # API keys
    openai_api_key: str = ""
    # None means "use the SDK default (https://api.openai.com/v1)". The
    # shipped `.env.example` pre-sets this to the Vocareum endpoint
    # because course workspaces issue Vocareum keys. Empty / whitespace
    # values from `.env` are coerced to None so the OpenAI SDK never
    # receives `base_url=""` (which would point requests at nothing).
    openai_base_url: str | None = None

    @field_validator("openai_base_url", mode="before")
    @classmethod
    def _empty_base_url_is_none(cls, value: object) -> object:
        if isinstance(value, str) and value.strip() == "":
            return None
        return value

    # Chroma — embedded persistent store (no Docker). Files are written
    # under this path; safe to delete and reload via `make load-data`.
    chroma_path: str = "data/chroma"

    # Tracing — "phoenix" runs an embedded Arize Phoenix UI at the host/port
    # below. "none" disables tracing entirely (useful for tests and CI).
    tracing_backend: Literal["phoenix", "none"] = "phoenix"

    # Phoenix (used when tracing_backend == "phoenix")
    phoenix_embedded: bool = True
    phoenix_host: str = "0.0.0.0"
    phoenix_port: int = 6006
    phoenix_working_dir: str = "data/phoenix"
    phoenix_project_name: str = "llm-ops-capstone"
    # Keep the redacted question and answer on the request span. Off by default:
    # redaction does not catch every personal detail.
    trace_content: bool = False

    # Models
    model_complex: str = "gpt-4o"
    model_simple: str = "gpt-4o-mini"
    # Optional third tier. Empty (default) keeps the two-tier router.
    model_budget: str = ""
    embedding_model: str = "text-embedding-3-small"

    # Application
    cost_log_path: str = "data/cost_log.jsonl"

    # Catalog. The manifest is written by ingestion; until it exists the
    # committed directory is the catalog.
    catalog_dir: str = "data/products"
    catalog_manifest_path: str = "data/catalog_manifest.json"
    # Answer list, filter, superlative and numeric comparison questions exactly
    # from the catalog, with no model call.
    structured_answers: bool = True
    # Append catalog values for requested attributes the model left out.
    completeness_check: bool = True
    # Check generated claims against catalog records: contradictions are
    # withheld, and fully verified answers skip the paid judge call.
    fact_check: bool = True

    # Service controls. With no API keys, only direct local requests are served.
    api_keys: str = ""
    allow_unauthenticated: bool = False
    rate_limit_per_minute: int = 120
    max_request_bytes: int = 16384
    daily_cost_limit_usd: float = 1.0
    # Upper bound on generated tokens per answer; 0 leaves the provider default.
    max_completion_tokens: int = 0

    # Reliability
    # Per-request timeout for OpenAI calls (the SDK default is 10 minutes).
    openai_timeout_s: float = 60.0
    # Block the answer when the hallucination judge itself fails. Off by
    # default: the judge fails open and the failure is counted in /metrics.
    judge_fail_closed: bool = False
    # Hold streamed tokens until output checks pass (safe, but no TTFT gain).
    stream_buffer_until_checked: bool = False

    # Guardrails — output-side
    # FactualConsistency NLI scanner's minimum entailment score.
    #
    # **Dormant under the current default scanner.** The live `/query`
    # route uses the LLM-judge scanner at
    # `src.guardrails.llm_judge.output_guards` (FPR=0.00, TPR=1.00 on
    # the golden cohort — see
    # docs/verifications/2026-04-30-llm-judge-vs-nli-comparison.md).
    # This setting only takes effect if the operator manually swaps the
    # `check_hallucination` import in `src/gateway/routes.py` back to
    # `src.guardrails.llm_guard.output_guards`. Kept in `Settings`
    # because REQ-018 / PR #27 introduced it as a documented config
    # surface; removing it would break any operator who pinned a value
    # in their `.env`.
    #
    # Historical context: the value `0.05` was empirically tuned on
    # 2026-04-29 via `make tune-factuality`. NLI on paragraph-level RAG
    # output has structurally high false-positive rates (40% FPR at
    # this threshold). That's why the default scanner was swapped — see
    # docs/verifications/2026-04-29-factuality-threshold-tuning.md for
    # the original calibration data.
    guardrails_factuality_min_score: float = 0.05


settings = Settings()
