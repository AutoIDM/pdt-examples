# meltano-mock

This app is a complete Meltano project that runs on Windows, Linux, and macOS with no credentials. `tap-mock` reads `data/customers.csv` and keeps `updated_at` as its bookmark. `target-duckdb` loads the rows into DuckDB, and dbt counts the customers by email domain. The `load` job writes the counts to `outbox/`, which stands in for another system. CI runs the app twice on Windows and Linux, and the second run must start from the bookmark of the first.

Use it as the model for a new Meltano app. It follows "Meltano apps" in the [pdt platforms guide](https://github.com/AutoIDM/pdt/blob/main/docs/platforms.md#meltano-apps), and also these rules.

## Set the Python of the plugins

`python:` at the top of `meltano.yml` sets the Python that Meltano makes each plugin environment with. Set it to the Python of the image the app deploys with: `3.13` for the generated Dockerfile, or the version in the `FROM` line of your own `Dockerfile`. An app on the Windows provider has no image, so pick a version that every plugin has wheels for.

Without it, Meltano uses the Python that runs Meltano. On your computer that can be newer than the image, and a plugin package with no wheel for that Python, such as `duckdb`, then fails to build.

## Keep the bookmarks in a SQLite file in `state/`

`run.py` points `MELTANO_DATABASE_URI` at a SQLite file in its copy of `state/`. Meltano keeps the bookmarks in this system database when `meltano.yml` sets no state backend. Build the URI the same way on every operating system:

```python
"MELTANO_DATABASE_URI": "sqlite:///" + (state_dir / "meltano.db").as_posix(),
```

Do not set `MELTANO_STATE_BACKEND_URI` to a `file://` folder. On Windows, Meltano reads the folder from the host part of that URI, so the URI that `Path.as_uri()` gives fails with `WinError 123`, and `file:C:/...` fails with `Errno 22`.

## Send no message from a model with no rows

When a dbt model gives the rows of an alert or another message, one row is one message, and zero rows is no message. dbt-duckdb (1.11 and 1.12) writes an `external` CSV model that has no rows as the header and one row of empty values. The dbt view of the model hides that row, but a tap that reads the file, such as `tap-csv`, gives one record with empty values. So:

- The step that sends the message skips a record with an empty key, and sends nothing when no record is left.
- The app records each key it sent, never an empty key.
- The model leaves out the keys already sent with `not exists`, not `not in`. When the list of a `not in` holds one NULL, the query returns no rows, so no message goes out again.
