# Compare one pipeline run against a reference copy of the same run, e.g. the
# London run on the local workstation against the laptop's 2026-12-08 run.
# Comparison functions are in R/compare.R (tested in tests/testthat/test-compare.R).
#
# Run after targets::tar_make(), from the project root:
#   Rscript analysis/compare_runs.R
# or with other directories:
#   Rscript analysis/compare_runs.R <new_derived> <ref_derived> <new_outputs> <ref_outputs>
#
# Compares every .tif under the reference derived directory and every .csv in
# the reference output directory (figures are not compared). Not compared:
# objects held only in the targets store (e.g. vegetation_patch_labels).
# The check_* CSVs come from analysis/map_composites.R, not tar_make(), so
# they are listed as "only in reference" unless that script was run too.
# Prints summaries and writes them as CSV next to the new outputs. Peak memory
# ~4.3 GB on London (two bands held in memory at a time).

library(dplyr)
library(purrr)
library(readr)

targets::tar_source("R") # for compare_rasters() and compare_tables()

args <- commandArgs(trailingOnly = TRUE)
run_name <- "london_rui_2022"
dirs <- list(
  new_derived = file.path("data/derived", run_name),
  ref_derived = file.path("data/reference_laptop", run_name),
  new_outputs = file.path("outputs", run_name),
  ref_outputs = "data/reference_laptop/outputs"
)
if (length(args) == 4) dirs[] <- as.list(args)

# ---- Files present in one run only -------------------------------------------
# Earlier comparison results are excluded so a rerun does not compare them.
list_rel <- function(dir, pattern) {
  list.files(dir, pattern = pattern, recursive = TRUE) |>
    discard(\(f) startsWith(basename(f), "compare_runs_"))
}
tifs_ref <- list_rel(dirs$ref_derived, "\\.tif$")
tifs_new <- list_rel(dirs$new_derived, "\\.tif$")
csvs_ref <- list_rel(dirs$ref_outputs, "\\.csv$")
csvs_new <- list_rel(dirs$new_outputs, "\\.csv$")

cat("Only in reference:", c(setdiff(tifs_ref, tifs_new), setdiff(csvs_ref, csvs_new)), "\n")
cat("Only in new run:  ", c(setdiff(tifs_new, tifs_ref), setdiff(csvs_new, csvs_ref)), "\n\n")

# ---- Rasters -----------------------------------------------------------------
raster_results <- intersect(tifs_ref, tifs_new) |>
  map(\(f) {
    compare_rasters(
      new = terra::rast(file.path(dirs$new_derived, f)),
      ref = terra::rast(file.path(dirs$ref_derived, f))
    ) |>
      mutate(file = f, .before = 1)
  }, .progress = "rasters") |>
  list_rbind()

cat("Rasters: files with a geometry mismatch, and bands with any difference\n")
cat("(no rows means identical):\n")
raster_results |>
  filter(!geometry_ok | na_mismatch > 0 | inf_mismatch > 0 | n_diff > 0) |>
  print(n = Inf, width = Inf)
cat("Bands compared:", sum(raster_results$geometry_ok), "\n\n")

# ---- Tables ------------------------------------------------------------------
read_table <- function(path) read_csv(path, show_col_types = FALSE)
csv_results <- intersect(csvs_ref, csvs_new) |>
  map(\(f) {
    compare_tables(
      new = read_table(file.path(dirs$new_outputs, f)),
      ref = read_table(file.path(dirs$ref_outputs, f))
    ) |>
      mutate(file = f, .before = 1)
  }) |>
  list_rbind()

cat("Tables:\n")
print(csv_results, width = Inf)

# ---- Write -------------------------------------------------------------------
write_csv(raster_results, file.path(dirs$new_outputs, "compare_runs_rasters.csv"))
write_csv(csv_results, file.path(dirs$new_outputs, "compare_runs_tables.csv"))
