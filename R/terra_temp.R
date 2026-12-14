# Housekeeping for terra's temporary files in per-layer loops.
#
# When a raster is too large to hold in memory (England on the local
# workstation, London on the laptop), terra writes every intermediate result
# to a temporary GeoTIFF (spat_*.tif in terraOptions()$tempdir) and keeps it
# until the R session ends. In the England timing test (2026-12-13/14) one
# surface-distance layer left ~1.7 GB of intermediates every ~52 s, so three
# layers in one target peaked at ~440 GB of temp space.
#
# The location of the temp folder is not set here: terra uses R's tempdir(),
# which follows the TMPDIR environment variable at R start-up, so point
# TMPDIR at a large disk on machines that need it (e.g.
# TMPDIR=/mnt/storage/tmp). It is machine-specific, so it is not a config key.
#
# terra::tmpFiles(remove = TRUE) is not safe inside a loop: it deletes every
# temp file, including those backing earlier layers' results and the inputs.
# with_temp_cleanup() instead deletes only the files created while one layer
# was computed, keeping the ones the result still reads from.

# Evaluate `expr`, which returns one SpatRaster, then delete the terra temp
# files created during the evaluation that the result does not read from.
# Also runs gc(), so in-memory intermediates (C++ objects R does not count)
# are freed too; see vegetation_enclosures() in R/patches.R.
#
# Assumes nothing else in the session (e.g. a parallel thread) creates terra
# temp files that must outlive this call while `expr` runs; targets workers
# are separate processes with their own tempdir, so they are safe.
with_temp_cleanup <- function(expr) {
  temp_dir <- terra::terraOptions(print = FALSE)$tempdir
  before <- terra_temp_files(temp_dir)
  result <- expr # evaluates the (lazy) argument here
  gc()
  created <- setdiff(terra_temp_files(temp_dir), before)
  needed <- normalizePath(terra::sources(result)[terra::sources(result) != ""], mustWork = FALSE)
  # A kept .tif may have sidecars (e.g. .tif.aux.xml) that share its name.
  is_needed <- purrr::map_lgl(created, \(file) any(startsWith(file, needed)))
  unlink(created[!is_needed])
  result
}

# terra temp files (spat_*) in a folder, as normalised full paths.
terra_temp_files <- function(temp_dir) {
  list.files(temp_dir, pattern = "^spat_", full.names = TRUE) |>
    normalizePath(mustWork = FALSE)
}
