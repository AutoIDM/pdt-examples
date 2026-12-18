# pdt-examples
pdt-examples represents real customer projects.

## purpose
These exercise real scenarios against real systems.

The purpose is to ensure that pdt works with real scenarios. It is not to verify that pdt itself works in all environments. See [verify](https://github.com/AutoIDM/pdt/tree/main/verify) in the pdt repository for comprehensive pdt tests.

## principles
pdt-examples:
- Every app pins the newest pdt release in the `pdt-cli` line at the top of its `run.py`. `pdt upgrade` raises the pins.
- pdt-examples ci runs `pdt validate` and `pdt run hello-world` with that pdt release, and fails if they fail.

## CI variables
Each app's env vars are CI/CD variables of this project. To copy them from an app's `.env` without showing a value, run `uv run scripts/push_env.py <app>`.

## todo - these go somewhere

verify docs:
- test all docs both repos: document & run tests directly from documentation

## support

[AutoIDM](https://www.autoidm.com/service?utm_source=pdt_examples&utm_medium=referral&utm_campaign=pdt) makes pdt. Any issues, questions, ideas, or concerns? Use any of these methods to get a hold of us:

1. [Discord](https://autoidm.com/discord)
2. Report a problem at https://github.com/AutoIDM/pdt-examples/issues.
