# Energy job finder

GitHub runs this every 30 minutes, scores each new energy job out of 10 against your profile, and updates your Career Force page. Most runs stay quiet and only email you when something genuinely new matches. The first run past 05:00 Berlin time each day also sends a guaranteed digest, so you hear from it once a day even if nothing new turned up. Once it's set up it runs on its own. Claude isn't involved and nothing costs money.

## How often you actually hear from it

- **New posting found:** emailed on the next run, so usually within 30 minutes, occasionally longer if GitHub's own scheduler is busy (it doesn't promise exact timing, and says so in its own docs). This isn't instant, but it's the shortest practical interval without GitHub starting to delay or drop runs.
- **Quiet day:** one guaranteed email, as close to 06:30 Berlin as GitHub's scheduler allows that day, saying nothing new was found. You will never go a day without hearing from it.
- **Busy day:** you may get a few emails through the day as new postings land, instead of one batch each morning.

## What it searches

| Source | Key needed | Regions |
|---|---|---|
| Bundesagentur für Arbeit (federal job board) | none | Germany. Runs 17 searches a day |
| Arbeitnow | none | Mostly Germany, UK, France, Switzerland, with some wider Europe |
| Adzuna | free key (optional) | Germany, Austria, Netherlands, France, Poland, Italy, Spain, UK, **and India**, all with one key |
| Company career boards | none | 1KOMMA5°, gridX, TWAICE (checked live), Entrix, Node Energy, Statkraft, plus some others I guessed |

LinkedIn and Xing aren't included because their terms forbid automated access and they block it. Use the manual add field under "My applications" on the page to log a job you found there yourself, tagged with its source.

## Regions

You want Germany and its neighbours first, the rest of Europe and the UK still welcome, and India as well. Nothing outside those three groups shows up.

- **Central Europe** (Germany, Austria, Switzerland, Poland, Czechia): full score.
- **Rest of Europe, including the UK**: scores 0.4 lower, flagged "UK/Europe, not Central Europe".
- **India**: scores 0.4 lower, flagged "India".
- **Everywhere else** (US, Canada, Australia, Gulf states, East Asia and so on): dropped.
- **A location the finder doesn't recognise**: kept, not dropped, flagged "check location, not recognised" so a parsing gap never silently hides a real match.

## How the score works (out of 10)

- **Skill fit, up to 6.** Five groups of terms from your CV: optimisation (MILP, Pyomo, dispatch...), simulation (Modelica, Dymola, FMU...), energy data (forecasting, day-ahead, SQL...), software (Python, FastAPI, Docker...) and energy assets (battery, heat pump, CHP...). A group earns full points for two or more matching terms and 60% for one.
- **Energy domain, up to 2.** A job with no link to energy is dropped. That's why a plain Python job never shows up.
- **Seniority, up to 1.5.** Junior or graduate titles score best. Senior titles score less and are capped at 6.4 (Worth a look, not Apply). Lead, head-of and manager titles are capped at 4.5.
- **Language, 0.5.** Lost when the posting asks for German above B1. Those jobs are also capped at 6, so you decide on them yourself.
- **Region, up to -1.** See above.
- **Dropped before scoring:** student jobs (Werkstudent, theses, Ausbildung), sales and Vertrieb, trading desks, and field or trade work (Monteur, Inbetriebnahme, Techniker). Also dropped: anywhere outside the wanted regions.
- **Apply** at 6.5 or more. **Worth a look** from 5 to 6.4.

Every job lists where its points came from. All of this is in `config/profile.yaml` and you can change it there.

## One-time setup (about 15 minutes)

### 1. Turn on two-step verification in Gmail and make an app password
1. Open https://myaccount.google.com/security and turn on **2-Step Verification**, if it isn't on yet.
2. Open https://myaccount.google.com/apppasswords, type `job finder` as the name and click **Create**.
3. Copy the 16-letter password Google shows you. Don't paste it anywhere except step 3 below.

### 2. Put this project on GitHub
This repository should be **public**, because GitHub Pages is only free for public repositories. Only the job listings and your skill keywords are public. Your board, your documents and your email address are not.

### 3. Add your secrets to GitHub
In the repository, go to **Settings → Secrets and variables → Actions → New repository secret** and add:

| Name | Value |
|---|---|
| `GMAIL_ADDRESS` | your Gmail address |
| `GMAIL_APP_PASSWORD` | the 16-letter app password |
| `EMAIL_TO` | optional. Another address to receive the digest |
| `ADZUNA_APP_ID`, `ADZUNA_APP_KEY` | optional. Free from https://developer.adzuna.com |

### 4. Turn on the web page
Go to **Settings → Pages**. Under Source, choose **Deploy from a branch**, then branch `main` and folder `/docs`, and click **Save**. The page appears at `https://<your-username>.github.io/<repo-name>/` within a few minutes.

### 5. Do a first run by hand
Go to **Actions → Daily energy jobs → Run workflow**. It takes 2 to 4 minutes. Then check your inbox, including spam the first time, and open the page.

## Using it

- **Email:** new matches only, best first, with the score, the reasons, the words to mirror in your CV and any skills the posting asks for that aren't on your CV. The footer shows which searches found good jobs and lists any source that failed.
- **Page, New jobs:** filter by score and date, save jobs to your board, and open the CV checklist for each job.
- **Page, My applications:** a Kanban board with five stages, upcoming dates, and document folders (as links to your files). These are saved in your browser, so use **Back up** to move them to another device.
- **Page, Keywords:** running totals for each search. Delete the searches that stay at zero for two weeks and try new ones in `config/sources.yaml`.
- **Agent panel:** type or tap the mic and say things like "top jobs today", "jobs above 7", "save 1", "CV help for 2", "move Siemens to interview" or "which keywords work". You can also paste a full job description to score it. Turn on "Read replies aloud" for spoken answers. The mic works in Chrome, Edge and Safari.

## Optional AI second opinion
Set `ai_scoring: true` in `config/profile.yaml` and add an `ANTHROPIC_API_KEY` secret. The run then asks a small Claude model to give a second score to up to 15 of the day's best jobs. This costs a few cents a day. It's off by default.

## Running it on your laptop
```
pip install -r requirements.txt
python -m jobfinder.run --sample    # offline demo
python -m jobfinder.run --dry-run   # real search, prints the digest, no email
python -m pytest -q tests
```
