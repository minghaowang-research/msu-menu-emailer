# MSU Menu Emailer

Daily email with MSU dining hall menus. Highlights beef, lamb, fish, and shellfish items. Recipients are BCC'd, so they do not see each other's email. Only addresses you put in the optional `CC_EMAILS` secret are visible to everyone.

Menus are fetched from the Nutrislice API (msu.nutrislice.com). The email is grouped by dining hall, with one row per meal (Breakfast, Lunch, Dinner) and each station (e.g. STACKS, THE GRILLE, TANDOORI) on its own line. Each hall title links to that hall's menu on msu.nutrislice.com.

## Setup (first time)

### 1. Fork this repo

Click **Fork** in the top right. This creates your own copy.

### 2. Create a Gmail app password

1. Go to [myaccount.google.com/apppasswords](https://myaccount.google.com/apppasswords)
2. You need 2-Step Verification enabled first ([myaccount.google.com/signinoptions/two-step-verification](https://myaccount.google.com/signinoptions/two-step-verification))
3. Under App passwords, enter a name (e.g. "MSU Menu") and click **Create**
4. Copy the 16-character password (spaces don't matter)

### 3. Add GitHub Secrets

In your forked repo:

1. Go to **Settings** > **Secrets and variables** > **Actions**
2. Click **New repository secret** and add these:

| Name | Value |
|---|---|
| `SENDER_EMAIL` | Your Gmail address (e.g. `you@gmail.com`) |
| `APP_PASSWORD` | The 16-character app password from step 2 |
| `RECIPIENT_EMAILS` | (Optional) Comma-separated emails you want to keep private (e.g. `me@gmail.com,friend@gmail.com`) |
| `CC_EMAILS` | (Optional) Comma-separated emails to show in Cc, visible to every recipient (e.g. your own). Everyone else is Bcc'd. |

### 4. Add your email

1. Click **emails.txt** in your repo
2. Click pencil icon (edit)
3. Replace `# your-email@gmail.com` with your real email (remove the `#`)
4. Add more emails on separate lines if you want
5. Click **Commit changes**

Or use the `RECIPIENT_EMAILS` secret (Settings > Secrets > Actions, comma-separated) to keep emails private. Both methods work together -- duplicates are automatically removed.

### 5. Test it

1. Go to **Actions** tab
2. Click **Daily MSU Menu Email**
3. Click **Run workflow** > **Run workflow**
4. Check your inbox in a minute or two

That's it! The email will now arrive every morning (see Schedule below).

---

## How to Customize (all on GitHub, no code needed)

### Add/remove email recipients

1. Click **emails.txt** above
2. Click pencil icon (edit)
3. Add or remove emails -- one per line
4. Lines starting with `#` are ignored
5. Click **Commit changes**

Or use the `RECIPIENT_EMAILS` secret for private emails (see step 3 above).

### Add/remove dining halls

1. Click **msu_menu.py** above
2. Click pencil icon (edit)
3. Find the `HALLS = {` section near the top
4. Add or remove halls -- each entry needs a display name, Nutrislice slug, and school ID
5. Click **Commit changes**

Currently active (in email order): The Edge at Akers, The Gallery at Snyder Phillips, South Pointe at Case, The State Room at Kellogg. Halls appear in the order listed in HALLS.

To find slugs and IDs for other halls, check the Nutrislice API: `https://msu.api.nutrislice.com/menu/api/schools`

### Change highlight keywords (beef, lamb, fish, etc.)

Items matching these keywords show up in a special box at the top of the email and are bolded in red in the menu.

1. Edit **msu_menu.py** on GitHub
2. Find `HIGHLIGHT_KEYWORDS = [` near the top
3. Add or remove keywords (lowercase, one per line inside the list)
4. Click **Commit changes**

Current keywords: beef, steak, sirloin, ribeye, filet, strip steak, flank, tenderloin, prime rib, short rib, brisket, tri-tip, pot roast, lamb, salmon, fish, tilapia, cod, shrimp, seafood, tuna, mahi, swordfish, trout, catfish, walleye, crab, lobster, scallop, calamari, pollock, halibut, perch, crawfish, snapper, grouper, bass, haddock, flounder, sole, anchovy, sardine, mackerel, whitefish.

These highlight and exclusion rules are based on my own taste; change them to fit yours.

Excluded from highlights: burger, taco (except salmon/shrimp/lamb burgers and tacos), gravy, salad (not standalone meat), S2 sushi station (always has fish), salad bar (cold/pre-made), Battered Pollock at The Gallery only (served there every day; highlighted at other halls), Scalloped Potatoes (not seafood), Crab Rangoon (everyday), anything vegan (no meat or seafood).

Basic beef not highlighted: any beef/steak item whose name has soup, au jus, sauce, hot dog, roast beef, sandwich, pizza, stromboli, pasta bake, or veggie. Edit `BASIC_BEEF` in **msu_menu.py** to change this. The email's Notes section lists every exclusion and why.

### Best Meals box

If one hall's meal has 2 or more kinds of highlighted food (Beef / Lamb / Seafood), it is listed in a green "Best Meals Today" box at the top, and that meal is shaded green in the hall's menu. On days when no meal qualifies, the box is simply not shown. Only steak-type cuts count as Beef (sirloin, brisket, short rib, pot roast, etc.); beef bulgogi and other generic beef dishes, and seafood soups, sauces and sandwiches, still show in red but do not count. Basic beef items (see above) are not highlighted at all. Edit `BEEF_CUTS`, `COMBO_SKIP`, or `combo_kind()` in **msu_menu.py** to change this.

### Hide stations from the menu

Some stations serve the same cold items or snacks every day, so they are left out of the menu to keep the email short. The email lists them in the Notes section at the bottom.

1. Edit **msu_menu.py** on GitHub
2. Find `HIDDEN_STATIONS = {` near the top
3. To show a station again, delete its line or put `#` in front of it. To hide another station, add a line like `"STATION NAME": "reason",` (use the station name exactly as it appears in the email)
4. Click **Commit changes**

Currently hidden: SALAD BAR, DELI, NOOK, DOLCE, ALLERGEN CONSCIOUS.

### Change the schedule

1. Edit **.github/workflows/daily-menu.yml**
2. Find the `cron:` line
3. Change the time using [crontab.guru](https://crontab.guru/) for help
4. Default: `0 6 * * *` = 6:00 UTC (2 AM EDT / 1 AM EST). GitHub Actions usually starts scheduled runs hours late, so this early time gets the email out in the morning

### Run it now (test)

1. Go to **Actions** tab
2. Click **Daily MSU Menu Email**
3. Click **Run workflow** > **Run workflow**

## Schedule

No email is sent unless The Edge at Akers, The Gallery and South Pointe at Case all have a menu posted. These halls open and close together, and around breaks Nutrislice can keep a menu up for a closed hall, so one missing menu means all halls are treated as closed (summer, winter break, holidays). The State Room at Kellogg is not part of this check (closed on weekends) and is listed under "Closed / No Menu" when it has no menu. The top of each email links to the official [dining hall hours](https://eatatstate.msu.edu/dining-hall-hours).


Runs daily via GitHub Actions, scheduled for 6:00 UTC (2 AM EDT / 1 AM EST). GitHub usually starts scheduled runs a few hours late (4-9 hours in Sep-Oct 2026), so the email typically arrives in the morning, but some days much later. The script uses the East Lansing date, so a late run still sends the right day's menu.
