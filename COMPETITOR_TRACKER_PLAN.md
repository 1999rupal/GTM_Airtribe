# Plan: "What did they change, and what should we fix?"

Reviewed 12 December 2026. Scope: hold (build the agreed idea, put the effort into accuracy).
Status: approved and built in `competitor-tracker/`. The AI steps have not been run with a real key.

## The idea in plain words

You tell it your website and your competitors' websites. It tells you:

1. What competitors changed, with the old and new words side by side.
2. Which lines on **your** site are now wrong or weak because of it.
3. What to write instead.

Free tools already do step 1. Steps 2 and 3 are the reason to build this.

**Example (made up):** your site says "The cheapest option for small teams, from $12".
A competitor drops to $10. The app shows your line, their price, and a suggested fix.

## What we tested, and what we learned

| Question | Result |
|---|---|
| Can we read real pricing pages? | Yes, 6 of 6: Cal.com, Calendly, SavvyCal, beehiiv, Kit, Mailchimp. Their robots.txt files allow it. |
| Can we show something on day one? | Probably. All 6 have a copy for most months of 2026 on the Internet Archive. Some copies are empty or incomplete. |
| Do companies publish claims about rivals that can be checked? | Yes. SavvyCal's Calendly page lists Calendly's prices "as of December 2026". Cal.com's makes feature claims. |
| Do those claims go out of date? | **Not proven.** Both pages looked recently updated. This is the biggest open question. |
| Can it go wrong? | Yes. A compressed old copy was misread and looked like a price change. Menu edits also looked like dozens of changes. |

## What the user sees

```
 START                    CHECKING                 REPORT
 My site                  Reading 7 pages   --->   1. Fix on your site   (first, most useful)
 Competitors (up to 3) -> "Calendly: read"         2. What they changed  (old | new)
 [Show me an example]     "X: couldn't read"       3. Nothing changed / couldn't read
                                                   [Copy report]
```

- The page opens with one sentence, such as "2 lines on your site need attention".
- "Nothing important changed" is a normal, good result and is said plainly.
- Every finding has a link to the page, the date, and the exact words.
- The user marks each finding "Useful" or "Not useful". Nothing is published or sent.

## How it works

```
 URL --> safety check --> fetch --> clean text --> save copy
                                       |
 older copy (saved, or archive) ----> compare --> changed lines only --> AI: does it matter?
                                                                              |
 my site text ----------------------------------------------------> AI: which of my lines
                                                                     are wrong or weak now?
                                                                              |
                                              code checks every quote <-------+--> report
```

| Part | Job | Reuses |
|---|---|---|
| `fetch.py` | Safe fetching, decompression, archive copies, readable text | New |
| `compare.py` | Find changed lines, ignore menus and reordering | New |
| `agent.py` | Two AI steps | `_ask()` and error messages from the call-notes `agent.py` |
| `checks.py` | Confirm each quote is on the page | `Transcript.locate()` from the call-notes `checks.py` |
| `store.py` | Saved copies as dated files | New |
| `app.py`, `check.py` | The page, and the same check as a command a scheduler can run weekly | New |

It goes in a new `competitor-tracker/` folder. The call-notes app stays where it is.

## Rules for being right

1. An empty or very short page means "couldn't read", never "they removed everything".
2. A missing price is not a removed price. Report a price change only when both the old and new
   price are seen with the same plan name and the same billing period.
3. If the text looks scrambled, stop. Never pass it to the AI.
4. Every finding needs an exact quote from both pages. Code checks it. No match, no finding.
5. An archive copy is labelled with its real date.
6. If the page can't settle it, say "check this by hand".

## What can go wrong

| Problem | What the app does | What the user sees |
|---|---|---|
| Site blocks us or robots.txt says no | Stop for that page | "We can't read this page" |
| Timeout or connection error | Try twice more, then skip | "This site didn't respond" |
| Unknown compression (gzip and others seen) | Decode if supported, else reject | "Couldn't read the old copy" |
| Prices load later with JavaScript | Rules 1 and 2 | "Prices weren't visible to us" |
| No archive copy | Save today's copy as the start | "First copy saved. Check again next week" |
| Archive is slow or down | Carry on without it | "No history available right now" |
| AI answer is cut off, invalid or refused | Show the raw changes only | "We found changes but couldn't explain them" |
| Missing or rejected key, rate limit | Existing messages | Same as the call-notes app |
| One of several sites fails | Keep the rest | A partial report that names what is missing |

## Safety

| Risk | Likelihood | Impact | Answer |
|---|---|---|---|
| Someone enters an internal address | Medium if hosted | High | Allow only public http and https addresses, and recheck after every redirect |
| A page hides instructions for the AI | Low | Medium | Page text is treated as data; quotes are checked; the AI can't take any action |
| Heavy load on other sites | Low | Medium | One page at a time, up to 3 pages per site, no logins |
| Wrong claim about a real company | Medium | High | The rules above, and a person reviews before using anything |

## Tests

- Saved pages for: gzip, unknown compression, empty page, menu-only change, reordered text,
  monthly versus yearly price, a real price change, and a hidden instruction.
- **The key test:** the same page saved twice must report nothing.
- **AI check:** 10 hand-labelled cases. No false price changes allowed; at least 8 of 10 right.
- No automated test depends on a live website.

## Speed, cost and upkeep

- First run: roughly 1 to 2 minutes, mostly reading pages and waiting for the AI (estimate).
- Cost: likely under $1 for a first run with 3 competitors (estimate, not measured). Only changed
  lines go to the AI, so later runs should cost less.
- Each run saves a short log: pages read, pages failed, findings, findings rejected by the checks.
- Runs locally first. Free hosting may wipe saved copies, so hosting needs a database later.
- Easy to undo: it is a separate folder.

## The demo

- **My site:** a made-up scheduling company with a few lines that are deliberately out of date.
  It is labelled as made up. This way the demo is reliable, and we don't call out a real company.
- **Competitors:** the real Calendly and Cal.com pages.
- **Then live:** type in any real public site as "my site".
- **Backup:** a saved run, in case the internet fails.

## Not in this version

Email or Slack delivery, logins, sales cheat sheets, charts, social media, job ads, reviews,
and pages behind a login.

## When to stop

Show the demo to 3 people who do marketing or product work. Ask: "When did a competitor change
last catch you out, and what did you have to fix?" If none of them can name a case, don't build
more.

## GSTACK REVIEW REPORT

| Review | Runs | Status | Findings |
|---|---|---|---|
| CEO review | 1 | Done with concerns | Idea changed from "track changes" to "fix your own site". 6 accuracy rules added. Demand not proven. |
| Outside second opinion | 0 | Not run | It needs a separate AI reviewer, which the user has not asked for. |
| Engineering review | 0 | Not run | Covered briefly above. |
| Design review | 0 | Not run | Covered briefly above. |

**VERDICT:** Worth a small build to test. Not yet proven as a business.

