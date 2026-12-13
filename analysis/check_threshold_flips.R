# Do machine-dependent rounding differences in surface distance move any
# cell across a reach threshold d?
#
# Compares the vegetation surface distances of the London run on the local
# workstation with the laptop's 2026-12-08 reference copy (max difference
# 9 mm, float32 rounding; wiki RUI definition, "Study-area edge effects").
# If no cell flips at any d, the machine does not affect reach results; if
# some do, reach rules need a tolerance (e.g. distance <= d + 0.01).
#
# Run from the project root, on the machine holding both copies:
#   Rscript analysis/check_threshold_flips.R [new_file ref_file]
# Prints one row per composite x threshold and writes it as CSV next to the
# new file. Peak memory: two bands held at a time (~0.5 GB each on London).

library(dplyr)
library(purrr)

targets::tar_source("R") # threshold_flips(), read_run_config()

args <- commandArgs(trailingOnly = TRUE)
files <- list(
  new = "data/derived/london_rui_2022/neighbourhood/surface_distance_vegetation.tif",
  ref = "data/reference_laptop/london_rui_2022/neighbourhood/surface_distance_vegetation.tif"
)
if (length(args) == 2) files[] <- as.list(args)

# Thresholds from the config, so the check follows the sweep values.
thresholds <- read_run_config()$neighbourhood$reach_distance_m

new <- terra::rast(files$new)
ref <- terra::rast(files$ref)
stopifnot(names(new) == names(ref), terra::compareGeom(new, ref))

results <- names(ref) |>
  map(\(band) {
    threshold_flips(new[[band]], ref[[band]], thresholds) |>
      mutate(composite = band, .before = 1)
  }) |>
  list_rbind()

print(results, n = Inf, width = Inf)
out <- file.path(dirname(files$new), "check_threshold_flips.csv")
readr::write_csv(results, out)
message("Written: ", out)
