# Checklist: Jarvis

Checked on 25 December 2026. Update a line when it changes, and check the whole list before you publish.

11 done, 12 to do, 1 need you, 16 not needed.

## Tests and releases

| | Item | Status | Note |
|---|---|---|---|
| [ ] | CI/CD | To do | No git repository or automatic checks yet. |
| [x] | Unit tests | Done | 93 of 93 passed on 25 December, in 7 files. |
| [x] | Smoke tests | Done | tests/test_desktop.py opens the real window. |
| [x] | Regression tests | Done | The same 7 files, run again after changes. |
| [ ] | Dependency audit | To do | 84 packages checked on 25 December. PyPDF2 was replaced by pypdf 7.4.2, which has no known problems. Still open: Pillow 13.0.0 has a moderate problem in ImageMath with no fix yet. Jarvis’s own code does not use ImageMath. |
| [ ] | Tested on several devices | To do | Tested only on this PC. |
| [ ] | Tested on slow networks | To do | Not measured. |
| – | Staging environment | Not needed | Runs only on your PC. Needed once it is online. |
| [ ] | Rollback plan for bad deploys | To do | No git history. The 24 December backup in _backup_2026-12-24 is the only way back. |

## Security

| | Item | Status | Note |
|---|---|---|---|
| – | Auth on every endpoint | Not needed | No accounts and no private endpoints. |
| [x] | Secrets kept out of the project | Done | None in the folder. There is no .gitignore yet: add one before using git. |
| – | Leaked keys rotated | Not needed | No leaked key was found. |
| [x] | Rate limiting | Done | Stops after a set number of tool calls and pauses when a service reports its limit. |
| – | Email auth (SPF, DKIM, DMARC) | Not needed | Sends no email. |

## Running it

| | Item | Status | Note |
|---|---|---|---|
| [ ] | Logging | To do | Keeps no log file, so a crash leaves no trace. |
| [ ] | Error tracking | To do | A log file on this PC is enough. |
| – | Alerting | Not needed | Nothing is running online. |
| – | Uptime monitoring | Not needed | Not online. |
| [ ] | Performance monitoring | To do | No measurements are kept. |
| – | Analytics | Not needed | Not online. |
| [ ] | Spend caps and billing alerts | Needs you | If you use a paid AI key, set a monthly limit in that provider’s account. |
| [ ] | Database or data backup | To do | Notes and reminders are in a small database (jarvis.db) with no copy. |
| [x] | Restore actually tested | Done | The 24 December project backup was unpacked on 25 December: all 390 files across all projects came back. Work done after that date is not in it. |
| – | Caching | Not needed | Not online. |
| – | Custom domain and SSL | Not needed | A desktop program. |

## AI

| | Item | Status | Note |
|---|---|---|---|
| [ ] | Evals | To do | No set of example requests that is scored against a real model. |
| [ ] | Prompt injection tests | To do | The prompt treats web pages, tool results and screen text as data, and the app asks before risky actions. No test tries an attack. |
| [x] | Fallback when the model is down | Done | Works without AI. Gemini also switches to a second model when the first is overloaded. |
| [x] | Token limits and context overflow | Done | Sends only the last 18 or so messages. |

## Pages and people

| | Item | Status | Note |
|---|---|---|---|
| [x] | 404, 500, empty and loading states | Done | Offline, microphone and unavailable states are tested. |
| [ ] | Accessibility | To do | Keyboard use is tested. No screen reader check. |
| – | SEO and AEO (sitemap, robots.txt, structured data) | Not needed | A desktop program, not a website. |
| – | OG images and favicon | Not needed | A desktop program, not a website. |
| – | Optimised images | Not needed | No web images. |
| – | Privacy policy and terms | Not needed | The README explains what leaves the PC. A policy is needed only if you give it to others. |
| – | Cookie consent | Not needed | Sets no cookies. |
| [x] | People can delete their account and data | Done | “Forget” removes what it remembered. |
| – | Password reset | Not needed | No accounts. |
| – | Email verification | Not needed | No accounts. |
| [x] | README | Done | README.md |
