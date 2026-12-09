"""Per-JD keyword-gap analysis (ATS match).

Extracts tech keywords the JD actually mentions, then checks which appear in the
resume text. Reports coverage %, matched, and missing keywords so tailoring can
close the gaps. Pure heuristic (no LLM) -> free, runs in the pipeline.
"""
from __future__ import annotations

import re

# Tech vocabulary. Each entry: canonical -> regex alternatives (lowercased).
# (?-i:...) is case-sensitive: "React" and "REST" are technologies, "react fast" and "the rest" are not
VOCAB: dict[str, str] = {
    "python": r"python", "java": r"\bjava\b", "c++": r"c\+\+", "c#": r"c#",
    "typescript": r"typescript", "javascript": r"javascript|js\b", "go": r"\bgolang\b|(?-i:Go)\b",
    "rust": r"\brust\b", "sql": r"\bsql\b", "bash": r"bash|shell scripting", "scala": r"\bscala\b",
    "kotlin": r"kotlin", "ruby": r"\bruby\b", "php": r"\bphp\b",
    # web / frontend
    "react": r"react\.?js|(?-i:React)", "next.js": r"next\.?js", "node.js": r"node\.?js", "angular": r"angular",
    "vue": r"vue", "html/css": r"html|css", "graphql": r"graphql", "rest": r"(?-i:REST(?:ful)?|RESTful)",
    "redux": r"redux", "tailwind": r"tailwind",
    # backend / data stores
    "fastapi": r"fastapi", "django": r"django", "flask": r"flask", "express": r"express\.?js|(?-i:Express)",
    "postgresql": r"postgres", "mysql": r"mysql", "mongodb": r"mongo", "redis": r"redis",
    "dynamodb": r"dynamodb", "elasticsearch": r"elasticsearch|elastic search",
    "pgvector": r"pgvector", "grpc": r"grpc",
    # ml / ai
    "pytorch": r"pytorch|torch", "tensorflow": r"tensorflow", "scikit-learn": r"scikit|sklearn",
    "xgboost": r"xgboost", "transformers": r"transformers", "hugging face": r"hugging ?face",
    "llm": r"\bllm(s)?\b|large language model", "rag": r"\brag\b|retrieval[- ]augmented",
    "nlp": r"\bnlp\b|natural language", "computer vision": r"computer vision|\bcv\b",
    "lora": r"lora|peft|fine-tun(?:e|ed|ing)", "embeddings": r"embedding", "spark": r"spark",
    # data eng / cloud / infra
    "kafka": r"kafka", "airflow": r"airflow", "dbt": r"\bdbt\b", "snowflake": r"snowflake",
    "databricks": r"databricks", "aws": r"\baws\b|amazon web services", "gcp": r"\bgcp\b|google cloud",
    "azure": r"azure", "docker": r"docker", "kubernetes": r"kubernetes|k8s", "terraform": r"terraform",
    "ci/cd": r"ci/cd|continuous integration", "github actions": r"github actions",
    "prometheus": r"prometheus", "grafana": r"grafana", "microservices": r"microservice",
    "distributed systems": r"distributed system", "streaming": r"stream(ing)?",
    "etl": r"\betl\b|elt\b", "data pipeline": r"data pipeline",
    # practices / concepts
    "a/b testing": r"a/b test|experimentation", "unit testing": r"unit test|pytest|jest",
    "agile": r"agile|scrum", "low latency": r"low[- ]latency", "scalability": r"scalab(?:le|ility)",
    "system design": r"system design", "api design": r"api design",
}


def _present(pattern: str, text: str) -> bool:
    # whole words, with simple plural/verb endings: "rest" must not match "restore",
    # "lora" must not match "exploration", "css" must not match "access"
    return re.search(rf"(?<![a-z0-9])(?:{pattern})(?:s|es|ing|ed)?(?![a-z0-9])", text, re.IGNORECASE) is not None


def analyze(jd_text: str, resume_text: str) -> dict:
    # not lowercased: _present ignores case except for the case-sensitive entries
    jd = jd_text or ""
    res = resume_text or ""
    jd_keywords = [canon for canon, pat in VOCAB.items() if _present(pat, jd)]
    matched, missing = [], []
    for canon in jd_keywords:
        pat = VOCAB[canon]
        (matched if _present(pat, res) else missing).append(canon)
    total = len(jd_keywords)
    coverage = round(100 * len(matched) / total) if total else 100
    return {
        "coverage_pct": coverage,
        "jd_keyword_count": total,
        "matched": sorted(matched),
        "missing": sorted(missing),
    }
