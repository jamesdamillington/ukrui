# Tests for R/terra_temp.R. terra is forced to write every result to disk in
# a fresh temp folder, as it does for rasters too large for memory.

local_terra_on_disk <- function(env = parent.frame()) {
  temp_dir <- withr::local_tempdir(.local_envir = env)
  old <- terra::terraOptions(print = FALSE)[c("tempdir", "todisk")]
  terra::terraOptions(tempdir = temp_dir, todisk = TRUE)
  withr::defer(terra::terraOptions(tempdir = old$tempdir, todisk = old$todisk), envir = env)
  temp_dir
}

# One target cell in the top-left corner; everything else NA.
corner_target <- function() {
  terra::rast(nrows = 10, ncols = 10, xmin = 0, xmax = 250, ymin = 0, ymax = 250,
              crs = "EPSG:27700", vals = c(1, rep(NA, 99)))
}

test_that("with_temp_cleanup keeps only the files the result reads from", {
  temp_dir <- local_terra_on_disk()
  target <- corner_target() * 1 # written to a temp file, created before the call

  result <- with_temp_cleanup({
    doubled <- target * 2 # intermediate: should be deleted
    terra::distance(doubled)
  })

  remaining <- terra_temp_files(temp_dir)
  expect_true(all(normalizePath(terra::sources(result)) %in% remaining))
  expect_true(normalizePath(terra::sources(target)) %in% remaining)
  expect_length(remaining, 2) # target's input and the result; no intermediate
  expect_equal(terra::values(result)[1], 0) # result still readable
})

test_that("with_temp_cleanup keeps earlier results in a per-layer loop", {
  temp_dir <- local_terra_on_disk()
  target <- corner_target()

  layers <- purrr::map(1:3, \(i) with_temp_cleanup(terra::distance(target * i)))
  stacked <- terra::rast(layers)

  expect_equal(terra::nlyr(stacked), 3)
  expect_equal(unname(unlist(terra::values(stacked)[100, ])), rep(sqrt(2) * 225, 3),
               tolerance = 1e-6)
  expect_length(terra_temp_files(temp_dir), 3) # one file per layer result
})

test_that("with_temp_cleanup works when the result is in memory", {
  target <- corner_target()
  result <- with_temp_cleanup(terra::distance(target))
  expect_equal(terra::sources(result), "")
  expect_equal(terra::values(result)[1], 0)
})
