# Catch outdated claims on your website before your customers do

Your site says "the cheapest" or "the only one". Then a competitor changes something and your
claim is wrong. This app finds those claims on your site and shows what competitors say now.

It's free, and it never publishes or sends anything. You check every claim yourself.

## Run it

You need Python 3.10 or newer. You don't need a key or an account.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
streamlit run app.py --server.address localhost
```

The last option keeps the app private to your computer. It also turns on the parts that save
things: your list of websites, "my last check" and paid AI. Without it, the app runs as a
public website (see below).

## Try it

1. **Show me an example** opens a finished report. Tidyslot is made up. The Calendly and
   Cal.com quotes are real.
2. **Fill in a made-up company**, then **Check now**, runs the check on those sites today.
3. Type any public website as "your website" to check that one.

## What the free check does

It looks on your site for sentences that claim the lowest price, claim to be the only or first
one, or say what a competitor does. Next to each, it shows what competitors' pages say about
the same thing, and marks what is new.

It uses plain word rules, so:

- It can't tell you if a claim is wrong. You read the pair and decide. Some will be fine.
- It can miss risky claims that are worded in an unusual way.
- It doesn't write new wording. **Get help with the wording, for free** gives you text to paste
  into any free AI chat.

You judge one claim at a time: still true, needs fixing or not sure. At the end you get a fix
list to copy. Copy it before you refresh or start a new check, because your answers aren't kept.

## Check every week

Run a check in the app once. Then this repeats it, compares with your last check, and is free:

```bash
python check.py
```

To run it every Monday at 9, add this line with `crontab -e`, using your own folder:

```
0 9 * * 1 cd "/path/to/competitor-tracker" && .venv/bin/python check.py
```

Your computer must be awake at that time. Reports are saved in `data/reports/`.

## Put it online

The app can run free on [Streamlit Community Cloud](https://share.streamlit.io). You must be
an **admin** of the GitHub repo, or use your own copy (fork) of it.

1. Sign in at <https://share.streamlit.io> with GitHub and choose to create an app from a repo.
2. Pick the repo and the `main` branch. For the main file, enter `competitor-tracker/app.py`.
3. In the advanced settings, choose Python 3.12. Leave the secrets empty.
4. Deploy, then open the link in a private window and run **Show me an example** and one check.

On a public website:

- Visitors don't share anything. We don't save their website, competitors or answers. The run
  log keeps only counts.
- Paid AI is off, so visitors can't spend your credit. Don't add a Claude key there.
- "My last check" is off, because there are no accounts to save it under.
- There are limits: 3 checks at once and 60 an hour for everyone, and 10 an hour in one tab.
  Change them at the top of `hosting.py`.
- The app refuses to open addresses inside private networks.

If you host it somewhere that puts another program in front of the app on the same computer,
set `TRACKER_PUBLIC=1` so it still knows that it is public.

## Optional: paid AI

Tick **Optional: use paid AI** to have Claude judge the claims and write new wording. We guess
it costs $0.30 to $0.60 a check. **It has not been tried with a real key yet.**

- Paste a key from <https://platform.claude.com/keys/api-keys> on the start screen, or copy
  `.env.example` to `.env` and put it there. A saved key is never used unless you ask.
- For the weekly command, add `--ai`.
- Code checks every quote the AI gives, but that doesn't prove it understood the pages. To
  score it on ten marked cases, run `python tests/ai_cases.py`. This costs a little.

## Limits

- It reads up to 3 pages for each site: the home page and, where it finds them, pricing,
  features or comparison pages. Give a full page address to check only that page.
- It can't see text that loads later with JavaScript, or pages behind a login.
- It follows each site's robots.txt, so some sites can't be read.
- Old copies come from the Internet Archive, which is sometimes slow or has gaps. If a copy
  only half loaded, nothing on that page is marked as new.
- With paid AI, your pages and your competitors' pages are sent to the Claude API.
- The first check of a competitor can take a minute or more. Later ones are faster, until the
  host restarts and clears the saved old copies.

## Files

- `fetch.py`: reads pages safely
- `compare.py`: finds changed words
- `claims.py`: the free check
- `agent.py` and `verify.py`: the optional AI, and the checks on what it says
- `tracker.py`: runs a full check
- `store.py`: saved copies, logs and feedback
- `app.py` and `review.py`: the start page, the report and the one-at-a-time review
- `hosting.py`: the limits and rules for a public website
- `check.py`: the weekly command
- `samples/make_example.py`: rebuilds the example from the live sites
- `tests/`: run with `pip install -r requirements-dev.txt` and `pytest`
