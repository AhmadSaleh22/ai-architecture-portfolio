"""Embedding models. The model id (with its digest when known) is stored with the index;
a query embedded with a different model is refused instead of silently returning bad matches."""
import hashlib
import json
import math
import urllib.request

import numpy as np

from . import config
from .arabic import normalize


class HashEmbedder:
    """Character n-gram hashing. No download, deterministic: used for tests and CI.
    It matches spelling, not meaning, so the real runs use a multilingual model."""
    dim = 1024

    def __init__(self):
        self.id = "hash-ngram-v1"

    def embed(self, texts):
        out = np.zeros((len(texts), self.dim), dtype=np.float32)
        for i, t in enumerate(texts):
            for w in normalize(t).split():
                w = f"#{w}#"
                for n in (3, 4, 5):
                    for j in range(max(1, len(w) - n + 1)):
                        h = int.from_bytes(hashlib.blake2b(w[j:j + n].encode(), digest_size=4).digest(), "little")
                        out[i, h % self.dim] += 1.0
            norm = np.linalg.norm(out[i])
            if norm:
                out[i] /= norm
        return out


class OllamaEmbedder:
    def __init__(self, model):
        self.model = model
        self.id = f"ollama:{model}@{self._digest()}"

    def _post(self, path, body):
        req = urllib.request.Request(config.OLLAMA_URL + path, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=120) as r:
            return json.loads(r.read())

    def _digest(self):
        with urllib.request.urlopen(config.OLLAMA_URL + "/api/tags", timeout=10) as r:
            tags = json.loads(r.read())
        for m in tags.get("models", []):
            if m["name"] in (self.model, self.model + ":latest"):
                return m["digest"][:12]
        raise RuntimeError(f"Ollama model {self.model} is not pulled. Run: ollama pull {self.model}")

    def embed(self, texts):
        vecs = []
        for i in range(0, len(texts), 16):
            vecs += self._post("/api/embed", {"model": self.model, "input": texts[i:i + 16]})["embeddings"]
        a = np.array(vecs, dtype=np.float32)
        a /= np.linalg.norm(a, axis=1, keepdims=True) + 1e-12
        return a


def get_embedder(spec=None):
    spec = spec or config.EMBED
    if spec == "hash":
        return HashEmbedder()
    if spec.startswith("ollama:"):
        return OllamaEmbedder(spec.split(":", 1)[1])
    raise ValueError(f"unknown embedder {spec}")
