"""Run this file to see what the search returns for a simple question."""

from fakes.embedder import WordCountEmbedder
from retrieval.index import Index

index = Index(WordCountEmbedder(), size=30, overlap=5)
index.add("refunds", "refund within thirty days of purchase")
index.add("policy", "the refund the customer the policy the terms the refund the account the policy the terms the refund")
for doc_id, score in index.search("the refund", k=2):
    print(f"{doc_id:10} {score:.2f}")
