# pdt-examples

Real example solutions built with [pdt](https://github.com/AutoIDM/pdt), the tool that runs your app in your own cloud.

## The examples

| App | What it does | Type | Systems |
| --- | --- | --- | --- |
| [hello-world](hello-world) | Logs a greeting; a starting template for a new app. | Job, daily | None |
| [azure-license-waste](azure-license-waste) | Finds Microsoft 365 licenses nobody uses and saves a workbook of them each run. | Job, weekly | Microsoft Graph |
| [license-dashboard](license-dashboard) | Shows where license spend goes unused, and lets admins ask `azure-license-waste` to unassign licenses on its next run. | Web app | Microsoft Entra sign-in |
| [intune-export](intune-export) | Exports the Intune configuration weekly and logs what changed since the last export. | Job, weekly | Microsoft Intune |
| [monday-orphaned-account-report](monday-orphaned-account-report) | Lists active Monday users who have no active Entra ID account. | Job, daily | Monday, Entra ID, email |
| [salesforce-netsuite-customer-sync](salesforce-netsuite-customer-sync) | Copies Salesforce accounts and contacts into NetSuite, as a full Meltano project. | Job, hourly | Salesforce, NetSuite |

Each app's `pdt.yml` opens with comments covering what it does, the env vars it needs, and the permissions to grant in each system.

## Try one

[Install pdt](https://github.com/AutoIDM/pdt#quick-start), clone this repository, and run the example that needs no credentials:

```
git clone https://github.com/AutoIDM/pdt-examples
cd pdt-examples
pdt run hello-world
```

## Support

[AutoIDM](https://www.autoidm.com/service?utm_source=pdt_examples&utm_medium=referral&utm_campaign=pdt) makes pdt. Any issues, questions, ideas, or concerns? Use any of these methods to get a hold of us:

1. [Discord](https://autoidm.com/discord)
2. Report a problem at https://github.com/AutoIDM/pdt-examples/issues.
