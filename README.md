> **This repo has two apps.** The main one is in [`competitor-tracker/`](competitor-tracker/README.md):
> it catches outdated claims on your website before your customers do. The call-notes app
> described below is an earlier idea.

# Call notes to CRM

Paste a sales call. Get CRM fields with proof, the gaps in your deal, and a follow-up email
to review. Nothing is sent or saved to a CRM automatically.

## Run it

You need Python 3.10 or newer and a Claude API account.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
streamlit run app.py --server.address localhost
```

The last option keeps the app private to your computer. Without it, others on your network
can open the app and use your API key.

For the API, do one of these:

- Run `ant auth login` if you have the `ant` command (`brew install anthropics/tap/ant`).
- Copy `.env.example` to `.env` and add your key from
  <https://platform.claude.com/keys/api-keys>.
- Paste a key on the start screen. It lasts only while the tab is open.

## Try it

1. Click **Show me an example** to see a finished result. It needs no key and was written
   by hand.
2. To run the AI on the same call, go back, click **Fill in a sample call**, then
   **Read my call**. It takes three model calls, so allow a minute or so.

The sample call has traps: a budget nobody approved, a CFO nobody has told, a discount the
rep can't offer, and a private chat after the buyers leave.

## What you see

One page, top to bottom: where the deal really stands, what to do next, the email to send,
and the fields for your CRM. Proof sits behind the expandable sections.

## How it works

| Feature | How it works |
|---|---|
| Fields with proof | Every value has a quote. Code checks that the quote is in your notes, and leaves the value out if it isn't. |
| Deal gaps | Checks six MEDDIC elements plus an agreed next meeting, with a question to ask for each gap. |
| Promises | Splits what you promised from what they promised, and flags vague ones. |
| Stage check | Judges the stage from the call alone. The model never sees the stage you picked. |
| Email safety | A separate step checks the draft for unsupported claims, unapproved promises and internal information. You must fix or keep each flagged line before you approve. |

## Limits

- The quote check proves the words were said. It does not prove the AI read them correctly.
- Notes can be up to 1,000,000 characters. Longer notes are refused, not cut short.
- Results last only while the browser tab is open.

## Deploy

On Streamlit Community Cloud, push this folder to GitHub, choose `app.py`, and add
`ANTHROPIC_API_KEY` under Secrets. Anyone who can open the app can then spend your API
credits, so keep it private, or leave the key out and have people paste their own.

Call notes are sent to the Claude API. Check that your company allows this first.

## Files

- `app.py`: the page
- `agent.py`: prompts and model calls
- `checks.py`: quote, stage and figure checks
- `export.py`: JSON and text export
- `schema.py`: data shapes
- `samples/`: sample call and saved example
- `tests/`: run with `pip install -r requirements-dev.txt` and `pytest`

To use another model, set `CLAUDE_MODEL`.
