# Tests for R/compare.R. Small synthetic rasters and tables with known
# differences; each test checks a difference is reported and nothing else is.

# A 3x3 distance-like raster with NA and Inf cells, as in the distance layers.
make_distance_raster <- function() {
  raster_from_matrix(matrix(c(
    0,  25,  Inf,
    25, NA,  50,
    Inf, 50, 75
  ), nrow = 3, byrow = TRUE))
}

# ---- compare_band -----------------------------------------------------------

test_that("compare_band reports no differences for identical rasters", {
  r <- make_distance_raster()
  result <- compare_band(r, r)

  expect_equal(result$na_new, 1)
  expect_equal(result$inf_new, 2)
  expect_equal(result$na_mismatch, 0)
  expect_equal(result$inf_mismatch, 0)
  expect_equal(result$n_diff, 0)
  expect_equal(result$max_abs_diff, 0)
})

test_that("compare_band reports changed finite values", {
  ref <- make_distance_raster()
  new <- ref
  new[1] <- 1.5 # 0 -> 1.5
  new[2] <- 26 # 25 -> 26
  result <- compare_band(new, ref)

  expect_equal(result$n_diff, 2)
  expect_equal(result$max_abs_diff, 1.5)
  expect_equal(result$na_mismatch, 0)
  expect_equal(result$inf_mismatch, 0)
})

test_that("compare_band reports finite-to-Inf and value-to-NA separately", {
  ref <- make_distance_raster()
  new <- ref
  new[6] <- Inf # 50 -> Inf
  new[9] <- NA # 75 -> NA
  result <- compare_band(new, ref)

  expect_equal(result$inf_mismatch, 1)
  expect_equal(result$na_mismatch, 1)
  # Cells that are not finite in both runs are left out of the value diffs.
  expect_equal(result$n_diff, 0)
  expect_equal(result$max_abs_diff, 0)
})

# ---- compare_rasters --------------------------------------------------------

test_that("compare_rasters returns one row per band, named by band", {
  r <- c(make_distance_raster(), make_distance_raster() * 2)
  names(r) <- c("a", "b")
  result <- compare_rasters(r, r)

  expect_equal(result$band, c("a", "b"))
  expect_true(all(result$geometry_ok))
})

test_that("compare_rasters flags a geometry mismatch instead of erroring", {
  ref <- make_distance_raster()
  new <- terra::crop(ref, terra::ext(0, 50, 0, 50))
  result <- compare_rasters(new, ref)

  expect_equal(nrow(result), 1)
  expect_false(result$geometry_ok)
})

test_that("compare_rasters flags a different band count", {
  ref <- make_distance_raster()
  result <- compare_rasters(c(ref, ref), ref)

  expect_false(result$geometry_ok)
})

# ---- compare_tables ---------------------------------------------------------

test_that("compare_tables reports identical tables", {
  ref <- tibble::tibble(zone = c("a", "b"), share = c(0.25, NA))
  result <- compare_tables(ref, ref)

  expect_true(result$same_shape)
  expect_true(result$identical)
  expect_equal(result$max_abs_diff, 0)
})

test_that("compare_tables reports a changed value", {
  ref <- tibble::tibble(zone = c("a", "b"), share = c(0.25, 0.75))
  new <- ref |> dplyr::mutate(share = share + c(0, 0.01))
  result <- compare_tables(new, ref)

  expect_true(result$same_shape)
  expect_false(result$identical)
  expect_equal(result$max_abs_diff, 0.01)
})

test_that("compare_tables reports a changed text value", {
  ref <- tibble::tibble(zone = c("a", "b"), share = c(0.25, 0.75))
  new <- ref |> dplyr::mutate(zone = c("a", "c"))

  expect_false(compare_tables(new, ref)$identical)
})

test_that("compare_tables reports a missing row as a shape difference", {
  ref <- tibble::tibble(zone = c("a", "b"), share = c(0.25, 0.75))
  result <- compare_tables(ref[1, ], ref)

  expect_false(result$same_shape)
  expect_false(result$identical)
  expect_true(is.na(result$max_abs_diff))
})

# ---- threshold_flips --------------------------------------------------------

test_that("threshold_flips counts cells that cross a threshold", {
  ref <- make_distance_raster() # finite values 0, 25, 25, 50, 50, 75
  new <- ref
  new[9] <- 75.009 # 75 -> just over 75: out of reach at d = 75
  new[6] <- 49.995 # 50 -> just under 50: still within 50 and 75

  result <- threshold_flips(new, ref, thresholds = c(50, 75))

  expect_equal(result$threshold, c(50, 75))
  expect_equal(result$n_in_ref, c(5, 6))
  expect_equal(result$n_in_new, c(5, 5))
  expect_equal(result$n_flip, c(0, 1))
  expect_equal(result$n_at_ref, c(2, 1))
  expect_equal(unique(result$max_abs_diff_near), 0.009, tolerance = 1e-6)
})

test_that("threshold_flips ignores NA and never counts Inf as in reach", {
  r <- make_distance_raster()
  result <- threshold_flips(r, r, thresholds = 1e6)

  # 8 valid cells (one NA); the two Inf cells are out of reach at any d.
  expect_equal(result$n_in_ref, 6)
  expect_equal(result$n_flip, 0)
})
