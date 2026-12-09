# Job App

Finds UK jobs that can sponsor a Skilled Worker visa, filters out the ones that can't,
and gives you a short list to act on. Searching and filtering use **no AI**.
Claude is only used when you press **Prepare** on a job you like.

## First-time setup (about 10 minutes)
1. Install Python 3.11+ from python.org (tick "Add Python to PATH").
2. Double-click **Install.bat**.
3. Copy the latest sponsor register CSV from GOV.UK to `data\sponsor_register.csv`.
4. Get a free Reed key at reed.co.uk/developers/jobseeker.
5. Double-click **Start_JobApp.bat**. The app opens in your browser. Paste the Reed key in Settings.
6. Optional: double-click **Setup_Daily_Scan.bat** so it scans every morning at 6am.
7. Optional: install Claude Code and sign in with your Pro plan, so Prepare drafts letters for you.

## Daily use
- Open the app, look at **New**. Each card shows the fit score, sponsor check, salary and whether it needs an account.
- **Prepare** makes a folder with the advert, your form answers and draft cover letter and CV wording.
- Read the drafts and `CHECK_ME.txt`, apply on the employer's site, then press **I've applied**.
- The app reminds you to follow up after 9 days.

## Where things are
- `profiles/<name>/profile.json`  search terms, places, salary floor, keywords
- `profiles/<name>/facts.md`      the only facts Claude may use
- `profiles/<name>/form_answers.txt`  copy-paste answers for forms
- `companies.json`  company career sites to check
- `applications/`   one folder per job you prepared
- `data/last_scan.log`  what the last scan did (send this to Claude if something breaks)

## AI for drafts (optional)
Prepare can draft a cover letter and CV wording with Gemini CLI or Claude Code, whichever is installed.
It tries them in the order set in settings.json (`"drafters": ["gemini", "claude"]`). If the first
one fails or has hit its usage limit, it moves on to the next one automatically.
- Gemini (through Google's Antigravity CLI): in PowerShell run
  `irm https://antigravity.google/cli/install.ps1 | iex`, open a new window, type `agy` once and sign in
  with Google (paste the code it gives you back into the window). Then type `/quit`.
- Claude Code: see claude.com/claude-code and sign in with your Claude Pro account.

## Gemini reads the adverts
After each scan, Gemini reads the top 8 new adverts (change `auto_read_top` in settings.json, 0 turns it off)
and puts a short verdict on each card: fit, gaps, visa, location, salary, red flags and what to lead with.
For any other job, press **Ask Gemini** on its card. The visa rules it uses are in `profiles/visa_rules.md`,
checked on 3 December 2026. Update that file if the rules change.

## Prepare: finished CV and cover letter
Press **Prepare** on a job. Gemini (or Claude if Gemini is out of allowance) writes the content, and the app
builds a one-page CV PDF in your usual layout and a cover letter PDF, named after the role (never the company).
On the **Ready to send** tab use **Open CV** and **Open cover letter**. Always read **CHECK_ME.txt** first.
To change the wording, edit **content.json** in the job's folder (Notepad is fine), save, then press **Rebuild PDFs**.
`cover_letter.txt` and `cv_wording.txt` are plain copies for pasting into application forms.

## Dashboard
The **Dashboard** tab shows what is waiting, what closes soon, applications per week, follow-ups due,
Gemini's verdicts, sponsor status, pay ranges and where jobs came from. It updates every 30 seconds.

## Where it searches
- Reed: within 40 miles of Coventry and Birmingham, plus the whole UK. Permanent, fixed-term and contract.
- NHS Jobs: within 40 miles of Coventry, plus the whole UK. Bands 5 to 7.
- jobs.ac.uk: universities and research bodies across the UK.
- Graduate schemes: Reed, jobs.ac.uk and Adzuna, using the graduate_terms in your profile.
- Adzuna: the whole UK (a big aggregator). Needs a free App ID and App Key from developer.adzuna.com (Settings).
- Arbeitnow UK: jobs from company application systems (Greenhouse, SmartRecruiters and others). No key needed.
- Indeed (optional, off by default): double-click Install_Indeed.bat once, then tick it in Settings.
- Company careers sites in companies.json: UKAEA, Amazon (UK) and JLR to start with. Add more in Settings by
  pasting a careers link from Workday, SmartRecruiters, Greenhouse, Lever, Ashby, amazon.jobs or an RSS job feed.
Not searched: LinkedIn, Totaljobs, CV-Library, Find a Job and Civil Service Jobs.
Use their own email alerts for those.

## Free AI options (Settings)
- NVIDIA: free hosted models (Nemotron by default). Paste a key from build.nvidia.com. Reads up to 15 adverts per scan.
- Ollama: runs on this laptop. Open the Ollama app, then tick "Use Ollama as a backup".
Reading order: NVIDIA, Gemini, Ollama. Drafting order: Gemini, NVIDIA, Claude, Ollama.

## Background reader
Settings > "Keep reading adverts in the background": while the app is open, the free AI (NVIDIA, then Ollama)
gives every job worth a look a verdict, best matches first, about one every 20 seconds. It never uses Gemini or
Claude. Read_Adverts.bat does the same with the app closed, and stops when everything has been read.
On the New, Fixed-term and Later tabs, filter by the AI's verdict: Apply, Maybe, Skip or Not read yet.

## Two people, one app (Gunjan and Bindu)
Pick the person from the dropdown next to the title. Each person has their own folder in `profiles/`
(`profile.json` for searches and salary, `facts.md` for the only facts the AI may use,
`form_answers.txt` for the copy buttons). Jobs, verdicts, applications and the dashboard are kept
separate per person. The morning scan now runs for everyone with a profile.

## New in December
- **Today's 5** at the top of the Dashboard: the five jobs most worth your time (sponsor, own-site apply, closing soon).
- **CV match %** on every card: which advert keywords you genuinely have, and which you don't.
- **Also posted by**: the same job from several agencies is shown once.
- **Form answers** tab: one-press copy buttons for common application questions.
- **Sponsor finder** tab: licensed sponsors that keep appearing in your scans. Add their careers page and it's checked daily.
- **Interview prep**: move a job to Interview and a prep pack is written for it.
- **Phone alerts** (Settings, Notifications): install the free ntfy app, press Make my topic, subscribe to it.
- **Phone access** (Settings): open the app on your phone over home Wi-Fi with a 6-digit PIN.

## Advert safety and copy check (ideas from Mads Lorentzen's ai-job-search)
- **Advert guard** (`app/posting_guard.py`): before any AI reads or drafts from an advert, hidden characters are
  removed and lines written to an AI ("ignore previous instructions", "if you are an AI, start your reply with...")
  are held back. Anything held back shows as a WARNING on the card's verdict and in CHECK_ME.txt.
- **Copy check** (`app/echo_check.py`): after Prepare, CHECK_ME.txt lists any run of 5 or more words the drafts
  copied straight from the advert, so you can reword it. Tool names, keyword lists and the job title are fine to reuse.
  The drafting prompt now also tells the AI not to copy the advert's sentences.
- Test: `python tests/test_guard_echo.py` (no internet or personal files needed).
- Both are cut-down versions of `tools/posting_guard.py` and `10-echo-traps.md` from
  https://github.com/MadsLorentzen/ai-job-search (MIT licence).
