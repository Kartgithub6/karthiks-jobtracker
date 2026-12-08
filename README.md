# Energy job finder

Every morning at 06:30 (Munich time in winter) GitHub runs a search for new energy jobs in Germany, scores each one out of 10 against your profile, emails you the matches, and updates your Career Force page. Once it's set up it runs on its own. Claude isn't involved and nothing costs money.

## What it searches

| Source | Key needed | What it covers |
|---|---|---|
| Bundesagentur für Arbeit (federal job board) | none | Most German job ads, in German and English. Runs 17 searches a day |
| Arbeitnow | none | English-friendly tech and energy start-up jobs in Germany |
| Adzuna | free key (optional) | A large aggregator. It's skipped until you add a key |
| Company career boards | none | 1KOMMA5°, gridX, TWAICE (checked), plus some others I guessed |

LinkedIn and Xing aren't included because their terms forbid automated access and they block it. Use them by hand, with their own job alerts.

## How the score works (out of 10)

- **Skill fit, up to 6.** Five groups of terms from your CV: optimisation (MILP, Pyomo, dispatch...), simulation (Modelica, Dymola, FMU...), energy data (forecasting, day-ahead, SQL...), software (Python, FastAPI, Docker...) and energy assets (battery, heat pump, CHP...). A group earns full points for two or more matching terms and 60% for one.
- **Energy domain, up to 2.** A job with no link to energy is dropped. That's why a plain Python job never shows up.
- **Seniority, up to 1.5.** Junior or graduate titles score best. Senior titles score less. Lead, head-of and manager titles are capped at 4.5.
- **Language, 0.5.** Lost when the posting asks for German above B1. Those jobs are also capped at 6, so you decide on them yourself.
- **Dropped before scoring:** student jobs (Werkstudent, theses, Ausbildung), sales and Vertrieb, trading desks, and field or trade work (Monteur, Inbetriebnahme, Techniker).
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
