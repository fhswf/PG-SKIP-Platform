import pytest
from ingest import IngestSection, S3Config, download_s3, read_directory


class FakeS3:
    def __init__(self, keys):
        self.keys = keys

    def get_paginator(self, name):
        assert name == "list_objects_v2"
        return self

    def paginate(self, Bucket, Prefix):
        keys = [key for key in self.keys if key.startswith(Prefix)]
        # One object per page, to cover paging.
        return [{"Contents": [{"Key": key}]} for key in keys] or [{}]

    def download_file(self, bucket, key, path):
        with open(path, "w") as file:
            file.write(key)


def test_download_keeps_folders_and_skips_markers(tmp_path):
    prefix = "home/alice/docs/"
    client = FakeS3(
        [
            f"{prefix}.keep",
            f"{prefix}a.txt",
            f"{prefix}sub/",
            f"{prefix}sub/.keep",
            f"{prefix}sub/a.txt",
            f"{prefix}../../evil.txt",
            "home/alice/other/b.txt",
        ]
    )
    target = tmp_path / "target"
    assert download_s3(S3Config(bucket="b", prefix=prefix), target, client) == 2
    files = {p.relative_to(tmp_path).as_posix() for p in tmp_path.rglob("*") if p.is_file()}
    assert files == {"target/a.txt", "target/sub/a.txt"}


def test_s3_source_needs_credentials():
    with pytest.raises(ValueError, match="ingest.s3.bucket"):
        IngestSection(source_type="s3")
    IngestSection(source_type="s3", s3={"bucket": "b", "access_key": "a", "secret_key": "s"})


def test_documents_show_the_path_in_the_source(tmp_path):
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub/a.txt").write_text("Hallo")
    [document] = read_directory(tmp_path)
    assert document.metadata["file_path"] == "sub/a.txt"
    assert document.metadata["file_name"] == "a.txt"
