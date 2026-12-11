# Compare one pipeline run against a reference copy of the same run, e.g. the
# London run on glandon against the laptop's 2026-12-08 run. Same code, data
# and package versions should give the same outputs; differences point to
# machine-dependent behaviour (threads, BLAS, GDAL) worth understanding before
# scaling up to England.
#
# Run after targets::tar_make(), from the project root:
#   Rscript analysis/compare_runs.R
# or with other directories:
#   Rscript analysis/compare_runs.R <new_derived> <ref_derived> <new_outputs> <ref_outputs>
#
# Compares every .tif under the reference derived directory and every .csv in
# the reference output directory (figures are not compared). Not compared:
# objects held only in the targets store (e.g. vegetation_patch_labels).
# Prints summaries and writes them as CSV next to the new outputs.

library(dplyr)
library(purrr)
library(readr)
library(terra)

args <- commandArgs(trailingOnly = TRUE)
run_name <- "london_rui_2022"
dirs <- list(
  new_derived = file.path("data/derived", run_name),
  ref_derived = file.path("data/reference_laptop", run_name),
  new_outputs = file.path("outputs", run_name),
  ref_outputs = "data/reference_laptop/outputs"
)
if (length(args) == 4) dirs[] <- as.list(args)

#' Compare one band of two rasters cell by cell.
#'
#' Reads both bands into memory as vectors: much faster than repeated terra
#' passes on disk, and fine at London size (~67M cells, ~0.5 GB per band).
#' Not suitable for England-wide rasters, which would need terra block
#' processing instead.
#'
#' NA and Inf are counted separately because distance layers use Inf for
#' barrier/unreachable cells (see wiki "Raster codes"). max_abs_diff and
#' n_diff are over cells finite in both rasters; Inf-vs-finite disagreements
#' show up in inf_mismatch instead.
compare_band <- function(new, ref) {
  new <- values(new, mat = FALSE)
  ref <- values(ref, mat = FALSE)
  both_finite <- is.finite(new) & is.finite(ref)
  diff <- abs(new[both_finite] - ref[both_finite])
  tibble(
    na_new = sum(is.na(new)),
    na_ref = sum(is.na(ref)),
    na_mismatch = sum(is.na(new) != is.na(ref)),
    inf_new = sum(is.infinite(new)),
    inf_ref = sum(is.infinite(ref)),
    inf_mismatch = sum(is.infinite(new) != is.infinite(ref)),
    max_abs_diff = if (length(diff) > 0) max(diff) else NA_real_,
    n_diff = sum(diff > 0)
  )
}

#' Compare all bands of a raster file present in both runs.
#' Geometry (extent, resolution, CRS, band count) must match before cells are
#' compared; a mismatch is reported instead of an error.
compare_raster_file <- function(rel_path) {
  new <- rast(file.path(dirs$new_derived, rel_path))
  ref <- rast(file.path(dirs$ref_derived, rel_path))
  same_geom <- nlyr(new) == nlyr(ref) &&
    compareGeom(new, ref, stopOnError = FALSE, messages = FALSE)
  if (!same_geom) {
    return(tibble(file = rel_path, band = NA_character_, geometry_ok = FALSE))
  }
  map(seq_len(nlyr(ref)), \(i) {
    compare_band(new[[i]], ref[[i]]) |>
      mutate(file = rel_path, band = names(ref)[i], geometry_ok = TRUE,
             .before = 1)
  }) |>
    list_rbind()
}

#' Compare a CSV present in both runs. identical is strict equality after
#' reading; max_abs_diff is over numeric columns, rows matched by position
#' (the pipeline writes zones in a fixed order, so a reordering is itself a
#' difference worth seeing).
compare_csv_file <- function(file_name) {
  new <- read_csv(file.path(dirs$new_outputs, file_name), show_col_types = FALSE)
  ref <- read_csv(file.path(dirs$ref_outputs, file_name), show_col_types = FALSE)
  same_shape <- identical(dim(new), dim(ref)) && identical(names(new), names(ref))
  num_cols <- names(ref)[map_lgl(ref, is.numeric)]
  max_diff <- if (same_shape && length(num_cols) > 0) {
    map_dbl(num_cols, \(col) max(abs(new[[col]] - ref[[col]]), na.rm = TRUE)) |> max()
  } else {
    NA_real_
  }
  tibble(
    file = file_name,
    rows_new = nrow(new), rows_ref = nrow(ref),
    same_shape = same_shape,
    identical = isTRUE(all.equal(new, ref, tolerance = 0)),
    max_abs_diff = max_diff
  )
}

# ---- Files present in one run only -------------------------------------------
list_rel <- function(dir, pattern) {
  list.files(dir, pattern = pattern, recursive = TRUE)
}
tifs_ref <- list_rel(dirs$ref_derived, "\\.tif$")
tifs_new <- list_rel(dirs$new_derived, "\\.tif$")
csvs_ref <- list_rel(dirs$ref_outputs, "\\.csv$")
csvs_new <- list_rel(dirs$new_outputs, "\\.csv$")

cat("Only in reference:", c(setdiff(tifs_ref, tifs_new), setdiff(csvs_ref, csvs_new)), "\n")
cat("Only in new run:  ", c(setdiff(tifs_new, tifs_ref), setdiff(csvs_new, csvs_ref)), "\n\n")

# ---- Rasters -----------------------------------------------------------------
raster_results <- intersect(tifs_ref, tifs_new) |>
  map(compare_raster_file, .progress = "rasters") |>
  list_rbind()

cat("Rasters: bands with any difference (all zero means identical):\n")
raster_results |>
  filter(!geometry_ok | na_mismatch > 0 | inf_mismatch > 0 | n_diff > 0) |>
  print(n = Inf, width = Inf)
cat("Bands compared:", nrow(raster_results), "\n\n")

# ---- Tables ------------------------------------------------------------------
csv_results <- intersect(csvs_ref, csvs_new) |>
  map(compare_csv_file) |>
  list_rbind()

cat("Tables:\n")
print(csv_results, width = Inf)

# ---- Write -------------------------------------------------------------------
write_csv(raster_results, file.path(dirs$new_outputs, "compare_runs_rasters.csv"))
write_csv(csv_results, file.path(dirs$new_outputs, "compare_runs_tables.csv"))
