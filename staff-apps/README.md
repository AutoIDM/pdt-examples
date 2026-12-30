# Staff apps

Four small apps of the kind an office worker makes with Claude and wants to share with colleagues. Every room, person, price, and system in them is invented.

| App | What it does | What it is | What it reaches |
| --- | --- | --- | --- |
| [room-picker](room-picker) | Finds the smallest meeting room that fits. | One HTML page | Nothing |
| [public-holidays](public-holidays) | Shows when an office in another country is closed. | One HTML page | [Nager.Date](https://date.nager.at), a public list of holidays. It needs no key. |
| [expense-summary](expense-summary) | Adds up a CSV file of expenses by category, team, and person. | Python web app | Nothing |
| [kit-store](kit-store) | Shows which equipment is in stock and what to reorder. | Python web app | Kit Store, a made-up internal system. It needs an API key. |

## Open the two pages

Double-click `room-picker/room-picker.html` or `public-holidays/public-holidays.html`. Each page opens in your browser. There is nothing to install.

## Run the two web apps

This folder is a pdt project of its own. [Install pdt](https://github.com/AutoIDM/pdt#quick-start), then run pdt from inside this folder:

```
cd staff-apps
pdt validate
pdt run expense-summary
```

Then open http://127.0.0.1:8080. Press Ctrl+C to stop the app.

`pdt validate` checks only the two web apps. It skips a folder that holds just an HTML page.

## Try kit-store

Start it with `pdt run kit-store`. The first page says that the API key is missing, and what to do about it. That is on purpose.

Kit Store does not exist, so this folder has a small stand-in for it. To see the stock list:

1. Copy `kit-store/env.template` to `kit-store/.env`. The `.env` file holds the key and is never committed.
2. In one terminal, run `uv run kit-store/pretend_kit_store.py`.
3. In a second terminal, run `pdt run kit-store` and open http://127.0.0.1:8080.

On your computer kit-store has no sign-in, so it answers only your own computer. `pdt run` notes that the app listens on 127.0.0.1 only. That is right here, and a deployed kit-store listens as it should.

The stand-in runs only on your computer, so a deployed kit-store cannot reach it. Such an app says that Kit Store did not answer, until you point `KIT_STORE_URL` at a system of your own that gives the same kind of answer.

## Before you share a web app

In each app's `pdt.yml`, change `example.com` to your company's domain. In this folder's `pdt.yml`, set your own cloud account and region. `pdt deploy expense-summary --plan` then shows what a deploy would make and what it costs each month, and changes nothing.
