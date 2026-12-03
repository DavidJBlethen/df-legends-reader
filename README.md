# Legends Reader for Dwarf Fortress

Turns a Dwarf Fortress legends export into a readable, linked chronicle: a written biography for every
historical figure, a history for every site, realm and artifact, and maps, family trees and charts to go with them.

Legends mode holds an astonishing amount of history, but it's hard to read and harder to follow from one person
to the next. This reads the XML that Legends mode exports and writes it back out as prose you can browse.

![The overview page of a world](docs/overview.png)

## Using it

**In a browser (no installs).** Open the Reader, drop in your `legends.xml` and `legends_plus.xml`, and read.
Your files never leave your computer: the extractor runs inside the page. A 100-year world takes about
15 seconds, a 250-year one about 40. Worlds you've read are kept in your browser so they reopen instantly,
along with a compressed copy of their legends files (about a tenth of the size): **Read again** rereads a world
with the newest version of the Reader, and **Download files** gives the XML back if the originals are gone.

![The Reader's start screen](docs/reader.png)

**From the command line.** Needs only Python 3.8+, no packages:

```
python df_legends.py region1-00250-01-01-legends.xml
```

That writes `region1-00250-01-01-chronicle.html` next to the export: one self-contained file you can open,
keep or send to friends. Add `--db world.db` to also get a SQLite database of the raw data for your own queries,
or `--json data.json` for the narrated data.

### Exporting your world

1. In Dwarf Fortress, open **Legends** for your world and choose **Export XML**.
2. With [DFHack](https://github.com/DFHack/dfhack) installed, a `legends_plus.xml` is written at the same time.
   It's optional but recommended: it adds sexes, relationships, item types, the world map and much more.
3. The files land in your Dwarf Fortress folder, named like `region1-00250-01-01-legends.xml`.

## What you get

- **Biographies** for every figure: family, marriages, children, gods, offices, ambitions, false identities,
  skills and kills, then their life year by year, every event written as a sentence. Wounds name the body part
  struck or lost (for dwarves, humans, elves, goblins, kobolds and their kin) and how it was done.
- **Schemes, webs and feelings**: the plots each figure has in motion (assassinations, kidnappings, the pursuit
  of immortality), whom they fund, corrupt, obey or watch, their friends and grudges, how they feel about the
  people they know, and where they make their lair, hold court or live. Each section folds away.
- **The why behind the drama**: what swayed or thwarted each bribe and recruitment (a target's fearlessness,
  greed or contempt for the law), who framed whom, what disguise a trickster wore, which war a theft happened
  in, the dream or prayer behind a poem, the foe a weapon was named for, and the toll of each persecution.
- **How each life ended**: every dead figure's opening lines say when they died, how, by whose hand and with
  what weapon, where, and in which battle.
- **The transformed**: those a night creature remade are named by the race they were at each moment (the elf
  is abducted, the bleak troll goes raiding), their opening lines tell what they were born and what they
  became, and their loves timeline marks the change and starts the captor's marriage when they were taken.
- **Family trees** spanning grandparents to children, every box a link, with each child shown under the
  partner they had them with (unmarried co-parents included).
- **Loves and children over time**: a timeline for each figure with a lane per partner (lovers, marriages,
  divorces, deaths), every child a dot on the lane of the partner they had them with, and friendships and
  grudges as they formed. Couples who part and fall in love again get a span for each affair. Every birth to
  known parents is written into the chronicle too, and always shows on the parents' and child's pages.
- **The most compelling lives**, ranked: everyone is scored on power seized or lost, intrigue, curses and dark
  powers, captivity, violence, tragedy and lasting works, with a bonus for lives that touch several of these,
  and each says why it ranks where it does.
- **Curses and dark powers**: every curse laid, werebeast bite, transformation and return from death, and
  everyone who is a vampire, werebeast or necromancer or carries some other power.
- **A world map** drawn from the export's terrain, rivers, roads and peaks, every site coloured by its people.
  Site, realm and war pages zoom in to what matters.
- **Residents and losses** for every site and realm: recorded figures living there or belonging to it, year by
  year, with deaths, soldiers lost in battle, peoples taken in, and every attack, raid and conquest marked, plus
  each realm's head count at the chronicle's end. (The export keeps no full population history.)
- **Battles** with each side's forces and losses; **wars** with a timeline of their battles and a map of where
  they were fought.

  ![A battle page](docs/battle.png)

- **Offices over time** for every realm and group: who held each office, who died in it, who was overthrown.

  ![Offices over time](docs/offices.png)

- **Artifact histories**: who made each relic, who stole it, gave it away, coveted it or lost it.
- **Hover cards**: rest on any name for a quick summary without leaving the page.

  ![A hover card](docs/hover-card.png)

- Search, a back button with a trail of where you've been, a page for every year, and filters that hide
  everyday events (childhood friendships, settling down, festivals) until you want them.

## Hosting your own copy

The Reader is a static site. `npm install && python build.py` produces `dist/site/`, which you can upload to any
static host (Netlify, Cloudflare Pages, itch.io, your own server). The Python engine ships inside the folder, so
it doesn't depend on any outside download.

This repository also deploys itself to GitHub Pages: in the repository's **Settings > Pages**, set the source
to **GitHub Actions**, and every push to `main` rebuilds and publishes the Reader.

## How it's built

| File | What it is |
|---|---|
| `src/df_legends.py` | The extractor. Reads both XML files, merges them, and narrates every event, figure, site, realm, artifact and war. Standard library only. |
| `src/chronicle_template.html` | The viewer: one HTML page with all its styles and scripts, which renders the narrated data. It's also the Reader's start screen. |
| `build.py` | Bundles the two into `dist/df_legends.py` (one file to share), `dist/legends_reader.html` and `dist/site/`. |

The Reader runs the very same `df_legends.py` in the browser with [Pyodide](https://pyodide.org), in a web
worker, so the command line and the browser always produce the same chronicle.

`src/df_legends.py` also runs directly as long as `chronicle_template.html` sits next to it.

## Licence

MIT. See [LICENSE](LICENSE). Dwarf Fortress is made by Bay 12 Games and published by Kitfox Games; this project
isn't affiliated with either.
