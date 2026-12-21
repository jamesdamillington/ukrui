# Compare the R island rule (R/islands.R) with the Python one
# (src/ukrui/islands.py) on a run's island tables, for every island
# parameter set in the config sweep. Prints the island count per composite
# and set, and stops if any set differs.
#
# Run from the project root after tar_make() (needs the ukrui conda env's
# python; set UKRUI_PYTHON if it is not on PATH):
#   Rscript analysis/compare_island_rule.R            # London SE
#   RUI_RUN=england_rui_2022 Rscript analysis/compare_island_rule.R

source("R/islands.R")

python <- Sys.getenv("UKRUI_PYTHON", Sys.which("python"))
run <- Sys.getenv("RUI_RUN", "")
config <- yaml::read_yaml("config/config.yml")
run_name <- if (nzchar(run)) run else config$default_run %||% names(config$runs)[1]
nb_dir <- file.path(config$derived_dir %||% "data/derived", run_name, "neighbourhood")
sides_path <- file.path(nb_dir, "vegetation_patch_sides.csv")
pairs_path <- file.path(nb_dir, "vegetation_patch_road_pairs.csv")

sides <- readr::read_csv(sides_path, show_col_types = FALSE)
pairs <- readr::read_csv(pairs_path, show_col_types = FALSE)
island <- config$neighbourhood$island
sweep <- tidyr::expand_grid(
  settlement_ha = config$neighbourhood$island_min_settlement_ha,
  enclosure_min = island$enclosure_min,
  floor_min = island$floor_min,
  max_ha = config$neighbourhood$max_island_ha
)

# The Python rule over the same sweep, written to a temporary CSV.
python_csv <- tempfile(fileext = ".csv")
python_code <- sprintf(
  "
import itertools, pandas as pd
from ukrui.islands import island_patch_ids
sides = pd.read_csv('%s'); pairs = pd.read_csv('%s')
rows = []
for s, e, f, m in %s:
    for c in sides.composite.unique():
        for i in island_patch_ids(sides, pairs, c, s, e, f, m):
            rows.append((s, e, f, m, c, int(i)))
pd.DataFrame(rows, columns=['settlement_ha', 'enclosure_min', 'floor_min', 'max_ha', 'composite',
                            'patch_id']).to_csv('%s', index=False)
",
  sides_path, pairs_path,
  paste0("[", paste(sprintf("(%g, %g, %g, %g)", sweep$settlement_ha, sweep$enclosure_min,
                            sweep$floor_min, sweep$max_ha), collapse = ", "), "]"),
  python_csv
)
status <- system2(python, c("-c", shQuote(python_code)))
if (status != 0) stop("The Python island rule failed (is the ukrui env's python on PATH?).")
from_python <- readr::read_csv(python_csv, show_col_types = FALSE)

from_r <- sweep |>
  purrr::pmap(\(settlement_ha, enclosure_min, floor_min, max_ha) {
    island_patches(sides, pairs, settlement_ha, enclosure_min, floor_min, max_ha) |>
      dplyr::mutate(settlement_ha = settlement_ha, enclosure_min = enclosure_min,
                    floor_min = floor_min, max_ha = max_ha)
  }) |>
  purrr::list_rbind()

keys <- c("settlement_ha", "enclosure_min", "floor_min", "max_ha", "composite", "patch_id")
only_r <- dplyr::anti_join(from_r, from_python, by = keys)
only_python <- dplyr::anti_join(from_python, from_r, by = keys)

from_r |>
  dplyr::count(composite, enclosure_min, floor_min, max_ha, name = "islands") |>
  tidyr::pivot_wider(names_from = "max_ha", values_from = "islands", names_prefix = "max_") |>
  print(n = Inf)
cat(sprintf("Run %s: %d island patches over %d parameter sets; only in R: %d; only in Python: %d\n",
            run_name, nrow(from_r), nrow(sweep), nrow(only_r), nrow(only_python)))
if (nrow(only_r) + nrow(only_python) > 0) stop("The R and Python island rules differ.")
