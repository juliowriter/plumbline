"""Amazon Titan embeddings through Bedrock."""

import json
from concurrent.futures import ThreadPoolExecutor

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from plumbline.providers.base import ModelError

MODEL = "amazon.titan-embed-text-v2:0"
DIMENSIONS = 1024
WORKERS = 12


class TitanEmbedder:
    def __init__(self, region: str) -> None:
        # A new session reads the credentials file again, so refreshed ones are picked up.
        self._client = boto3.session.Session().client(
            "bedrock-runtime",
            region_name=region,
            config=Config(
                max_pool_connections=WORKERS,
                retries={"mode": "adaptive", "max_attempts": 8},
                read_timeout=20,
            ),
        )

    def _one(self, text: str) -> list[float]:
        body = json.dumps({"inputText": text, "dimensions": DIMENSIONS, "normalize": True})
        response = self._client.invoke_model(modelId=MODEL, body=body)
        return json.loads(response["body"].read())["embedding"]

    def embed(self, texts: list[str]) -> list[list[float]]:
        try:
            with ThreadPoolExecutor(max_workers=WORKERS) as pool:
                return list(pool.map(self._one, texts))
        except (BotoCoreError, ClientError) as error:
            raise ModelError("The embedding service is unavailable") from error
