# Compression Planner for Alliance Auth

Choose what you're building (for example a Moros) or paste in the minerals you need. The
planner works out the **cheapest compressed ore to buy and refine at your own structure**
and gives you a list you can paste straight into EVE's **Multibuy**.

## What it does

- **Builds from a blueprint.** Type the item and set the runs, blueprint ME, where you
  build (NPC station or Engineering Complex), your material rig and the system security.
  It uses EVE's own formula: `max(runs, ceil(round(runs x base x modifier, 2)))`.
- **Handles capital components.** Tick *I build the components myself* to break them down
  into minerals using their own blueprints. Components have their own ME and rig settings.
  A *Copy full mineral list* button gives you the complete bill of materials.
- **Mixes blueprint and paste.** You can choose a blueprint and paste extra materials as
  well. Both are combined.

- **Reads what you paste.** You can use the *Copy* button in the industry window,
  `Tritanium 1000000`, `Tritanium x1,000,000`, `1000000 Tritanium`, or tab-separated lists.
  If the same item appears more than once, the amounts are added together.
- **Finds the cheapest mix.** It solves a small optimisation problem across every compressed
  ore type and uses *your* refining yield %. It always buys in whole reprocessing batches
  (100 units), so nothing is left over that can't be refined.
- **Tops up with minerals when that's cheaper.** If a mineral is cheaper to buy directly,
  it buys it directly instead of over-buying ore. You can turn this off.
- **Includes hauling costs.** Enter your ISK per m³ to move goods from the market to your
  refinery. This is usually what makes compressed ore the better deal.
- **Subtracts what you already have.** Paste your hangar. Any compressed ore in it is counted
  as if you had already refined it.
- **Gives you a Multibuy list.** One click copies the list, then in game use
  *Market → Multibuy → Import from clipboard*.
- **Handles items that can't come from ore.** Things like capital components go in a
  separate list.
- **Shows the details.** You see the cost, cargo m³, how much you save compared with buying
  minerals outright, any spare minerals, and by-products.
- **Saves your plans.** You can reopen a plan, refresh it with current prices, or edit it
  into a new plan.

Prices come from Jita 4-4 sell orders (the 5% percentile, via Fuzzwork's market API).
Ore yields come from CCP's static data export, using Fuzzwork's CSV dump.

## Install

Run these in your Alliance Auth virtualenv.

```bash
pip install /path/to/aa-compression        # or the .zip / a git URL
```

Add the app to `myauth/settings/local.py`:

```python
INSTALLED_APPS += ["aa_compression"]
```

Then:

```bash
python manage.py migrate
python manage.py collectstatic --noinput
python manage.py compression_load_sde      # downloads ore yields, blueprints + prices (~25 MB download)
```

Restart Alliance Auth (for example `supervisorctl restart myauth:`).

### Give people access

In the admin, add the permission **`aa_compression | general | Can use the compression planner`**
to a group or state. Superusers can see the app straight away. The app appears in the side
menu as **Compression Planner**.

### Keep prices fresh (optional but recommended)

Prices also refresh automatically when someone runs a plan and the stored prices are more
than an hour old. To keep them warm in the background, add this to `local.py`:

```python
from celery.schedules import crontab

CELERYBEAT_SCHEDULE["aa_compression_prices"] = {
    "task": "aa_compression.tasks.update_compression_prices",
    "schedule": crontab(minute=15),          # hourly
}
CELERYBEAT_SCHEDULE["aa_compression_sde"] = {
    "task": "aa_compression.tasks.update_compression_sde",
    "schedule": crontab(minute=30, hour=11, day_of_week=3),  # weekly, after downtime
}
```

## Settings (all optional, in `local.py`)

| Setting | Default | What it does |
|---|---|---|
| `COMPRESSION_DEFAULT_YIELD_PERCENT` | `90.6` | Pre-filled refining yield. Set it to the number your reprocessing window shows. |
| `COMPRESSION_DEFAULT_HAUL_ISK_PER_M3` | `0` | Pre-filled hauling cost. |
| `COMPRESSION_PRICE_STATION_ID` | `60003760` | Market to price from (Jita 4-4). Amarr is `60008494`. A region ID also works. |
| `COMPRESSION_PRICE_FIELD` | `"percentile"` | Which sell number to use: `percentile`, `min`, `median` or `weightedAverage`. |
| `COMPRESSION_PRICE_MAX_AGE_MINUTES` | `60` | How old prices can be before a plan refreshes them. |
| `COMPRESSION_SDE_URL` | Fuzzwork CSV dump | Where ore data is downloaded from. |

## Blueprint bonuses used

| Option | Material reduction |
|---|---|
| Blueprint ME | 0-10% |
| Engineering Complex role bonus (Raitaru / Azbel / Sotiyo) | 1% |
| T1 / T2 material rig | 2.0% / 2.4%, multiplied by security |
| Security multiplier | high-sec x1.0, low-sec x1.9, null-sec / wormhole x2.1 |

All bonuses multiply together. Rigs only affect the item groups they're made for. If your
ship rig and component rig differ, set them separately (or set one to *No material rig*).
The live "Total material reduction" figure under the form shows the combined effect.

The maths assumes each component is built in **one job**, which can't be any larger than
the blueprint's max runs. If you split a component across several smaller jobs, rounding
can add a few extra units.

## Upgrading from 0.1

```bash
pip install -U /path/to/aa-compression
python manage.py migrate
python manage.py compression_load_sde      # loads the blueprints
```

Then restart Alliance Auth.

## Admin

Under **Compression Planner → Eve types** you can untick **enabled** on any ore you never
want suggested, for example moon ores or anything your market doesn't stock. Every user's
plans are listed under **Plans**.

## Commands

```bash
python manage.py compression_load_sde [--source /folder/with/csvs] [--no-prices]
python manage.py compression_update_prices
```

If your server can't reach fuzzwork.co.uk, download `invGroups.csv`, `invTypes.csv`,
`invTypeMaterials.csv`, `industryActivityProducts.csv` and `industryActivityMaterials.csv` from https://www.fuzzwork.co.uk/dump/latest/csv/ and use `--source`.

## Good to know

- **Use your real yield.** Results are only as good as the yield % you enter. Open the
  reprocessing window at your structure with an ore stack and copy the yield it shows.
- **Rounding is handled.** EVE rounds down the output of each refined stack. The planner
  includes that rounding, so you'll always end up with at least what you asked for. Any
  spare is shown.
- **By-products aren't counted as value.** Moon ores and some others give extra materials.
  These are listed as bonus by-products but don't lower the cost. Disable those ores in
  the admin if you don't want them.
