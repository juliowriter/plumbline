"""Where Markdown reports are kept. On disk in development, in S3 on AWS."""

from pathlib import Path
from typing import Any, Protocol
from uuid import UUID

from plumbline.config import Settings


class ReportStore(Protocol):
    def save(self, run_id: UUID, markdown: str) -> str: ...

    def load(self, key: str) -> str: ...


class DiskReports:
    def __init__(self, folder: str) -> None:
        self._folder = Path(folder)

    def save(self, run_id: UUID, markdown: str) -> str:
        self._folder.mkdir(parents=True, exist_ok=True)
        key = f"{run_id}.md"
        (self._folder / key).write_text(markdown, encoding="utf-8")
        return key

    def load(self, key: str) -> str:
        return (self._folder / Path(key).name).read_text(encoding="utf-8")


class S3Reports:
    def __init__(self, client: Any, bucket: str) -> None:
        self._s3 = client
        self._bucket = bucket

    def save(self, run_id: UUID, markdown: str) -> str:
        key = f"reports/{run_id}.md"
        self._s3.put_object(
            Bucket=self._bucket, Key=key, Body=markdown.encode(),
            ContentType="text/markdown; charset=utf-8",
        )  # fmt: skip
        return key

    def load(self, key: str) -> str:
        return self._s3.get_object(Bucket=self._bucket, Key=key)["Body"].read().decode()


def make_reports(settings: Settings) -> ReportStore:
    if not settings.reports_bucket:
        return DiskReports(settings.reports_dir)
    import boto3

    return S3Reports(boto3.client("s3", region_name=settings.aws_region), settings.reports_bucket)
