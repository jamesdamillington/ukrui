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
