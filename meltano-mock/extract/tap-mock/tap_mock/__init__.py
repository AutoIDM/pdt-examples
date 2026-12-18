"""Singer tap that reads customers from a CSV file, so the example needs no credentials."""

from __future__ import annotations

import csv
from datetime import datetime
from pathlib import Path

from singer_sdk import Stream, Tap
from singer_sdk import typing as th


class Customers(Stream):
    name = "customers"
    primary_keys = ["id"]
    replication_key = "updated_at"
    schema = th.PropertiesList(
        th.Property("id", th.IntegerType),
        th.Property("name", th.StringType),
        th.Property("email", th.StringType),
        th.Property("updated_at", th.DateTimeType),
    ).to_dict()

    def get_records(self, context):
        bookmark = self.get_starting_replication_key_value(context)
        self.logger.info("Reading rows changed after %s", bookmark)
        with Path(self.config["path"]).open(newline="", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                if bookmark is None or datetime.fromisoformat(row["updated_at"]) > datetime.fromisoformat(bookmark):
                    yield {**row, "id": int(row["id"])}


class TapMock(Tap):
    name = "tap-mock"
    config_jsonschema = th.PropertiesList(
        th.Property("path", th.StringType, required=True, description="The CSV file to read."),
    ).to_dict()

    def discover_streams(self):
        return [Customers(self)]
