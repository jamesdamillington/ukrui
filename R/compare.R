# Compare outputs of two runs of the pipeline, e.g. the same run on two
# machines. Identical code, data and package versions should give identical
# outputs; differences point to machine-dependent behaviour (threads, BLAS,
# GDAL) worth understanding before scaling up. Functions take objects and
# return tibbles; reading and writing are left to analysis/compare_runs.R.

# Compare one band of two rasters cell by cell.
#
# Reads both bands into memory as vectors: much faster than repeated terra
# passes on disk, and fine at London size (~67M cells, ~0.5 GB per band).
# Not suitable for England-wide rasters, which would need terra block
# processing instead.
#
# NA and Inf are counted separately because distance layers use Inf for
# barrier/unreachable cells (wiki "Raster codes"). max_abs_diff and n_diff
# are over cells finite in both rasters; Inf-vs-finite and NA-vs-value
# disagreements show up in inf_mismatch and na_mismatch instead.
compare_band <- function(new, ref) {
  new <- terra::values(new, mat = FALSE)
  ref <- terra::values(ref, mat = FALSE)
  both_finite <- is.finite(new) & is.finite(ref)
  diff <- abs(new[both_finite] - ref[both_finite])
  tibble::tibble(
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

# Compare all bands of two rasters, matched by position; one row per band.
# Geometry (extent, resolution, CRS, band count) must match before cells are
# compared; a mismatch gives a single row with geometry_ok = FALSE instead of
# an error, so one bad file does not stop a comparison of many.
compare_rasters <- function(new, ref) {
  same_geometry <- terra::nlyr(new) == terra::nlyr(ref) &&
    terra::compareGeom(new, ref, stopOnError = FALSE, messages = FALSE)
  if (!same_geometry) {
    return(tibble::tibble(band = NA_character_, geometry_ok = FALSE))
  }
  seq_len(terra::nlyr(ref)) |>
    purrr::map(\(i) {
      compare_band(new[[i]], ref[[i]]) |>
        dplyr::mutate(band = names(ref)[i], geometry_ok = TRUE, .before = 1)
    }) |>
    purrr::list_rbind()
}

# Compare two tables. identical is strict equality of values (attributes
# such as readr's column spec are ignored). max_abs_diff is over numeric
# columns with rows matched by position: the pipeline writes zones in a fixed
# order, so a reordering is itself a difference worth seeing. NA when shapes
# differ or there are no numeric values to compare.
compare_tables <- function(new, ref) {
  same_shape <- identical(dim(new), dim(ref)) && identical(names(new), names(ref))
  numeric_cols <- names(ref)[purrr::map_lgl(ref, is.numeric)]
  diffs <- if (same_shape) {
    numeric_cols |> purrr::map(\(col) abs(new[[col]] - ref[[col]])) |> unlist()
  }
  diffs <- diffs[!is.na(diffs)]
  tibble::tibble(
    rows_new = nrow(new),
    rows_ref = nrow(ref),
    same_shape = same_shape,
    identical = same_shape && isTRUE(all.equal(
      as.data.frame(new), as.data.frame(ref),
      tolerance = 0, check.attributes = FALSE
    )),
    max_abs_diff = if (length(diffs) > 0) max(diffs) else NA_real_
  )
}

# Count cells whose side of a distance threshold differs between two runs.
#
# Reach rules are hard thresholds (surface <= d), and many cells lie at
# exactly a threshold (3 or 4 cell steps of 25 m are exactly 75 or 100 m),
# so float rounding differences between machines (e.g. 9 mm, in-memory vs
# chunked gridDist) could move a cell from in reach to out of reach. One row
# per threshold:
#   n_in_new, n_in_ref  cells with distance <= threshold in each run
#   n_flip              cells within the threshold in one run but not the other
#   n_at_ref            cells within `near` metres of the threshold in ref, i.e.
#                       cells exposed to rounding
#   max_abs_diff_near   largest difference among cells finite in both and at
#                       most 1000 m in ref (the range reach rules use)
# NA cells are left out; Inf (barrier, unreachable) is never within reach.
# Reads one band into memory as vectors, like compare_band().
threshold_flips <- function(new, ref, thresholds, near = 0.01) {
  new <- terra::values(new, mat = FALSE)
  ref <- terra::values(ref, mat = FALSE)
  valid <- !is.na(new) & !is.na(ref)
  close <- valid & is.finite(new) & is.finite(ref) & ref <= 1000
  max_near <- if (any(close)) max(abs(new[close] - ref[close])) else NA_real_

  thresholds |>
    purrr::map(\(d) {
      in_new <- new[valid] <= d
      in_ref <- ref[valid] <= d
      tibble::tibble(
        threshold = d,
        n_in_new = sum(in_new),
        n_in_ref = sum(in_ref),
        n_flip = sum(in_new != in_ref),
        n_at_ref = sum(abs(ref[valid] - d) <= near),
        max_abs_diff_near = max_near
      )
    }) |>
    purrr::list_rbind()
}
