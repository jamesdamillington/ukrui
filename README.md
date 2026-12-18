# ukrui: the UK rural-urban interface and wildfire

This repository maps the rural-urban interface (RUI) in England from the
UKCEH Land Cover Map (LCM, 25 m) and tests which ways of defining it best
explain where vegetation fires happen and where they draw the most
firefighting resource. Wildland-urban interface (WUI) definitions come
from the United States (Radeloff et al. 2005;
[Schug et al. 2023](https://doi.org/10.1038/s41586-023-06320-0)). UK
landscapes are different: vegetation is mostly managed land (pasture,
arable, parks), and settlements range from cities to scattered hamlets.
The project builds candidate RUI definitions as reproducible rules with
parameters that can be swept, then compares them against fire records
from 2013 onwards.

Work is exploratory and in progress. Phase 1 covers England, with Greater
London and the six fire and rescue service areas around it as a first test
area; Phase 2 is a later project, also for England.
All thresholds shown here are provisional.

## Research questions

- **RQ1 Operationalisation:** how well do existing WUI and RUI definitions suit
  UK land cover and settlement patterns, what more flexible definitions
  could be used instead, and how sensitive is the RUI to parameter
  choices, including which land counts as vegetation (for example arable
  and improved grassland)?
- **RQ2 Validation:** which definitions best explain where fires occurred
  in England 2013-2023, after accounting for ignition pressure; do the
  rankings differ for all vegetation fires, fires that meet the NFCC
  wildfire criteria, and fires that needed the most resource; and do they
  hold when the zones change (LSOAs, regular grid cells)?
- **RQ3 Exposure:** how much population, housing, critical infrastructure
  and other values at risk lie in each RUI type, and how does exposure
  vary with deprivation and demographics?
- **RQ4 Change:** how has the RUI changed since 2007, and has fire
  activity tracked it? (Phase 2 or later.)

## Example output

![Provisional RUI types for north and east London and south Essex under two vegetation composites](docs/images/rui_types_london_essex.png)

Provisional RUI types for north and east London and south Essex from
LCM 2022, before any
testing against fires. Settlement cells (built patches of at least 0.4
ha) within 100 m surface reach of vegetation take the first type they
pass, in the order interface island, isolated interface, intermix,
classic interface. Vegetation within reach takes the type of the nearest
settlement, and every cell of an interface island (a vegetation patch
enclosed by settlement; patches facing each other across a major road are
judged together) is island; other vegetation is shown in green.
The top panel counts improved grassland but not arable land
as vegetation; the bottom panel counts arable too. With arable included,
much of rural Essex becomes intermix, and London's parks and green spaces
are interface islands under both. The rules and their parameters are set
out in the wiki page [RUI definition](docs/wiki/RUI%20definition.md).
Figure made by [analysis/figure_rui_types.py](analysis/figure_rui_types.py).

## Finding your way around

**Start with the wiki: [docs/wiki/Home.md](docs/wiki/Home.md).** It
records what has been decided and why, and the questions still open. The
code says what is done; the wiki says why it is done that way.

| Wiki page | What it covers |
| --- | --- |
| [Overview](docs/wiki/Overview.md) | Aims, research questions, phases, the pipeline at a glance |
| [Data](docs/wiki/Data.md) | Input datasets and the choices made about each |
| [RUI definition](docs/wiki/RUI%20definition.md) | How each RUI type is built from LCM, with its parameters |
| [Pipeline and roadmap](docs/wiki/Pipeline%20and%20roadmap.md) | The layers the pipeline builds, run times, next steps |
| [Validation](docs/wiki/Validation.md) | How definitions will be tested against fires |
| [Decisions](docs/wiki/Decisions.md), [Open questions](docs/wiki/Open%20questions.md) | Indexes across all pages |

Terms used across the project are defined in [GLOSSARY.md](GLOSSARY.md).

The code is in two halves that meet only through files:

| Path | What it holds |
| --- | --- |
| [src/ukrui/](src/ukrui/) | Python package for the raster stage: clipping, masks, surface distances, vegetation patches and enclosure, focal and edge layers, zonal summaries to LSOAs |
| [Snakefile](Snakefile) | Runs the raster stage, one rule per layer |
| [config/config.yml](config/config.yml) | Runs, paths, class groupings and every swept parameter; read by both halves |
| [_targets.R](_targets.R), [R/](R/) | R targets pipeline that reads the raster outputs for analysis (classification sweep, validation, exposure) |
| [analysis/](analysis/) | Exploratory scripts: maps of candidate rules, summaries by fire service area, figures |
| [tests/](tests/) | Python tests (`tests/python`) and R tests (`tests/testthat`), on synthetic data |

Input data (LCM, boundaries, fire records) and outputs are not in the
repository: LCM and some fire data are licensed. The wiki page
[Data](docs/wiki/Data.md) lists each source.

## Running it

Python environment from [environment.yml](environment.yml) (exact lock in
`conda-linux-64.lock`), then from the project root:

```sh
conda activate ukrui
pip install --no-deps -e .
snakemake --cores 4 --resources mem_mb=12000      # raster stage, default run
python analysis/map_rui_types.py                   # provisional RUI type maps
python -m pytest tests/python
```

R 4.6 with packages from [renv.lock](renv.lock), then
`targets::tar_make()`. Run times and memory use are in the wiki page
[Pipeline and roadmap](docs/wiki/Pipeline%20and%20roadmap.md).

## Licence

See [LICENSE](LICENSE).
