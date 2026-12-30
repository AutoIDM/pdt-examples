# pdt-examples

Real example solutions built with [pdt](https://github.com/AutoIDM/pdt).

## The examples

| App | What it does | Type | Systems |
| --- | --- | --- | --- |
| [hello-world](hello-world) | Logs a greeting; a starting template for a new app. | Job, daily | None |
| [azure-license-waste](azure-license-waste) | Finds Microsoft 365 licenses nobody uses and saves a workbook of them each run. | Job, weekly | Microsoft Graph |
| [azure-license-dashboard](azure-license-dashboard) | Shows where license spend goes unused, and lets admins ask `azure-license-waste` to unassign licenses on its next run. | Web app | Microsoft Entra sign-in |
| [intune-export](intune-export) | Exports the Intune configuration weekly and logs what changed since the last export. | Job, weekly | Microsoft Intune |
| [monday-orphaned-account-report](monday-orphaned-account-report) | Lists active Monday users who have no active Entra ID account. | Job, daily | Monday, Entra ID, email |
| [salesforce-netsuite-customer-sync](salesforce-netsuite-customer-sync) | Copies Salesforce accounts and contacts into NetSuite, as a full Meltano project. | Job, hourly | Salesforce, NetSuite |

[staff-apps](staff-apps) holds four small apps of the kind an office worker makes with Claude and wants to share: two HTML pages and two Python web apps, all with invented data. It is a pdt project of its own, so run pdt from inside that folder.

## Try one

[Install pdt](https://github.com/AutoIDM/pdt#quick-start), clone this repository, and run hello world:

```
git clone https://github.com/AutoIDM/pdt-examples
cd pdt-examples
pdt run hello-world
```

## Support

[AutoIDM](https://www.autoidm.com/service?utm_source=pdt_examples&utm_medium=referral&utm_campaign=pdt) makes pdt. Any issues, questions, ideas, or concerns? Use any of these methods to get a hold of us:

1. [Help center](https://autoidm.com/help?utm_source=pdt_examples&utm_medium=referral&utm_campaign=pdt)
2. [Discord](https://autoidm.com/discord?utm_source=pdt_examples&utm_medium=referral&utm_campaign=pdt)
3. Report a problem at https://github.com/AutoIDM/pdt-examples/issues.
