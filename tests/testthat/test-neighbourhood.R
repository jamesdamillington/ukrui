# Tests for R/neighbourhood.R. Rasters are small, 25 m cells on BNG.

# Vegetation (1) in the left column, water (13) in the middle column with a
# gap in the bottom row, built land (20) elsewhere:
#    1 20 13 20 20
#    1 20 13 20 20
#    1 20 20 20 20
water_with_gap <- matrix(c(
  1, 20, 13, 20, 20,
  1, 20, 13, 20, 20,
  1, 20, 20, 20, 20
), nrow = 3, byrow = TRUE)

# ---- class_mask --------------------------------------------------------------

test_that("class_mask gives 1 for listed classes, 0 for other classes, NA for NoData", {
  mask <- make_test_class_raster() |> class_mask(c(20, 21), name = "built")

  expect_equal(names(mask), "built")
  expect_equal(
    as_grid(mask),
    matrix(c(
      0, 0, 1, 1,
      0, 0, 1, 1,
      0, 0, 1, NA,
      0, 0, 1, NA
    ), nrow = 4, byrow = TRUE)
  )
})

test_that("class_mask rejects multi-layer rasters", {
  r <- make_test_class_raster()
  expect_error(class_mask(c(r, r), 1), "single-layer")
})

# ---- straight_distance ---------------------------------------------------------

test_that("straight_distance measures straight through water and NoData", {
  #    1 NA 13 20
  #   20 20 20 20
  classes <- raster_from_matrix(matrix(c(
    1, NA, 13, 20,
    20, 20, 20, 20
  ), nrow = 2, byrow = TRUE))
  distance <- class_mask(classes, 1) |> straight_distance()

  # The NoData cell is NA in the output but does not block the distance;
  # diagonals are true Euclidean distances, unlike gridDist paths.
  expect_equal(
    as_grid(distance),
    matrix(c(
      0, NA, 50, 75,
      25, sqrt(25^2 + 25^2), sqrt(50^2 + 25^2), sqrt(75^2 + 25^2)
    ), nrow = 2, byrow = TRUE),
    # terra::distance works in single precision: off-axis distances differ
    # from the exact values by about 1e-6 m.
    tolerance = 1e-6
  )
})

test_that("straight_distance is Inf on valid cells when there is no target", {
  classes <- raster_from_matrix(matrix(c(
    20, NA,
    20, 20
  ), nrow = 2, byrow = TRUE))
  distance <- class_mask(classes, 1) |> straight_distance()

  expect_equal(as_grid(distance), matrix(c(Inf, NA, Inf, Inf), nrow = 2, byrow = TRUE))
})

# ---- surface_distance ----------------------------------------------------------

test_that("surface_distance routes around water that straight_distance crosses", {
  classes <- raster_from_matrix(water_with_gap)
  vegetation <- class_mask(classes, 1)
  water <- class_mask(classes, 13)

  surface <- surface_distance(vegetation, water) |> as_grid()
  straight <- straight_distance(vegetation) |> as_grid()

  # Top row, fourth column: 75 m in a straight line, but the surface route
  # goes down through the gap in the bottom row and back up.
  expect_equal(straight[1, 4], 75)
  expect_gt(surface[1, 4], straight[1, 4])
  expect_true(is.finite(surface[1, 4]))
  # Water cells are Inf: surface fire cannot reach them. NA is kept for NoData.
  expect_equal(surface[1:2, 3], c(Inf, Inf))
  # The bottom row is open, so distances there match straight-line distance.
  expect_equal(surface[3, ], straight[3, ])
})

test_that("surface_distance treats NoData as passable, not as a barrier", {
  # Same layout, but the water column is NoData and there is no water.
  nodata_strip <- water_with_gap
  nodata_strip[nodata_strip == 13] <- NA
  classes <- raster_from_matrix(nodata_strip)
  vegetation <- class_mask(classes, 1)
  water <- class_mask(classes, 13)

  surface <- surface_distance(vegetation, water) |> as_grid()

  # Straight across the NoData strip along the top row: 3 cells of 25 m.
  expect_equal(surface[1, 4], 75)
  expect_true(all(is.na(surface[1:2, 3])))
})

test_that("a surface-or-spotting reach rule is TRUE/FALSE on water, never NA", {
  classes <- raster_from_matrix(water_with_gap)
  vegetation <- class_mask(classes, 1)
  water <- class_mask(classes, 13)

  # Thresholds chosen so that no water cell passes the surface test and only
  # some pass the spotting test: with NA on water, NA | FALSE would give NA.
  reach <- surface_distance(vegetation, water) <= 0 |
    straight_distance(vegetation) <= 25

  expect_false(anyNA(as_grid(reach)))
})

test_that("surface_distance is Inf for valid cells enclosed by water", {
  enclosed <- matrix(c(
     1, 13, 13, 13,
     1, 13, 20, 13,
     1, 13, 13, 13
  ), nrow = 3, byrow = TRUE)
  classes <- raster_from_matrix(enclosed)

  surface <- surface_distance(class_mask(classes, 1), class_mask(classes, 13)) |>
    as_grid()

  expect_equal(surface[2, 3], Inf)
})

test_that("surface_distance rejects masks on different grids", {
  small <- raster_from_matrix(matrix(1, nrow = 2, ncol = 2)) |> class_mask(1)
  large <- raster_from_matrix(matrix(1, nrow = 3, ncol = 3)) |> class_mask(1)

  expect_error(surface_distance(small, large), "same grid")
})

# ---- Pipeline helpers --------------------------------------------------------

test_neighbourhood_config <- list(
  built_composite = "built",
  vegetation_composites = c("veg_a", "veg_b"),
  barrier_groups = c("fresh", "salt", "mud"),
  ember_sets = list(trees = "wood", trees_heath = c("wood", "heath"))
)
test_class_groups <- list(wood = 1, heath = 9, fresh = 14, salt = 13, mud = 18, urban = 20)
test_composite_groups <- list(built = 20, veg_a = 1, veg_b = c(1, 9))

test_that("neighbourhood_class_sets resolves config names to class codes", {
  sets <- neighbourhood_class_sets(
    test_neighbourhood_config, test_class_groups, test_composite_groups
  )

  expect_equal(sets$built, 20)
  expect_equal(sets$barrier, c(13, 14, 18))
  expect_equal(sets$vegetation, list(veg_a = 1, veg_b = c(1, 9)))
  expect_equal(sets$ember, list(trees = 1, trees_heath = c(1, 9)))
  # Groups inside any vegetation composite; built and barrier groups are not.
  expect_equal(sets$labels, list(wood = 1, heath = 9))
})

test_that("neighbourhood_class_sets errors on unknown names", {
  bad_composite <- test_neighbourhood_config
  bad_composite$vegetation_composites <- "veg_z"
  bad_group <- test_neighbourhood_config
  bad_group$barrier_groups <- "lake"

  expect_error(
    neighbourhood_class_sets(bad_composite, test_class_groups, test_composite_groups),
    "veg_z"
  )
  expect_error(
    neighbourhood_class_sets(bad_group, test_class_groups, test_composite_groups),
    "lake"
  )
})

test_that("class_masks gives one named layer per class set", {
  classes <- raster_from_matrix(matrix(c(
    1, 9,
    20, NA
  ), nrow = 2, byrow = TRUE))

  masks <- class_masks(classes, list(veg_a = 1, veg_b = c(1, 9)))

  expect_equal(names(masks), c("veg_a", "veg_b"))
  expect_equal(as_grid(masks[["veg_a"]]), matrix(c(1, 0, 0, NA), nrow = 2, byrow = TRUE))
  expect_equal(as_grid(masks[["veg_b"]]), matrix(c(1, 1, 0, NA), nrow = 2, byrow = TRUE))
})

test_that("surface_distances and straight_distances keep layer names", {
  classes <- raster_from_matrix(water_with_gap)
  masks <- class_masks(classes, list(veg = 1, built = 20))
  water <- class_mask(classes, 13)

  surface <- surface_distances(masks, water)
  straight <- straight_distances(masks)

  expect_equal(names(surface), c("veg", "built"))
  expect_equal(names(straight), c("veg", "built"))
  # Each layer matches the single-layer function.
  expect_equal(as_grid(surface[["veg"]]), as_grid(surface_distance(masks[["veg"]], water)))
})

# ---- focal share ---------------------------------------------------------------

# Vegetation mask (1 = vegetation, 0 = other valid cell incl. water, NA =
# NoData), 4 rows x 3 columns. With r = 25 m the circular window is a cross:
# the cell and its four rook neighbours (diagonals are 35 m away).
#    1 0  0
#    1 NA 0
#    1 0  0
#    1 1  0
focal_test_mask <- function() {
  raster_from_matrix(matrix(c(
    1, 0, 0,
    1, NA, 0,
    1, 0, 0,
    1, 1, 0
  ), nrow = 4, byrow = TRUE))
}

test_that("focal_window is a 1/0 circle of cells whose centres are within the radius", {
  window <- focal_window(focal_test_mask(), 25)
  expect_equal(window, matrix(c(0, 1, 0, 1, 1, 1, 0, 1, 0), nrow = 3))
})

test_that("focal_share leaves NoData and cells beyond the edge out of the denominator", {
  mask <- focal_test_mask()
  share <- focal_share(mask, focal_window(mask, 25), name = "veg__r25m")

  expect_equal(names(share), "veg__r25m")
  # e.g. top-left: itself (1), right (0) and below (1) are valid; up and left
  # are beyond the edge, so 2/3. Row 3, column 2: up is NoData, so 2 of 4.
  expect_equal(
    as_grid(share),
    matrix(c(
      2 / 3, 1 / 3, 0,
      1,     NA,    0,
      3 / 4, 1 / 2, 0,
      1,     1 / 2, 1 / 3
    ), nrow = 4, byrow = TRUE)
  )
})

test_that("focal_valid_fraction is the valid share of the full window, NA on NoData", {
  mask <- focal_test_mask()
  fraction <- focal_valid_fraction(mask, focal_window(mask, 25), name = "r25m")

  expect_equal(
    as_grid(fraction),
    matrix(c(
      3, 3,  3,
      3, NA, 3,
      4, 4,  4,
      3, 4,  3
    ), nrow = 4, byrow = TRUE) / 5
  )
})

test_that("focal_shares gives one layer per mask layer and radius, matching focal_share", {
  veg <- focal_test_mask()
  other <- 1 - veg # same NoData, complementary set
  masks <- c(veg, other) |> setNames(c("veg_a", "veg_b"))

  shares <- focal_shares(masks, radii_m = c(25, 50))

  expect_equal(names(shares), c("veg_a__r25m", "veg_b__r25m", "veg_a__r50m", "veg_b__r50m"))
  expect_equal(
    as_grid(shares[["veg_a__r50m"]]),
    as_grid(focal_share(veg, focal_window(veg, 50)))
  )
  # Complementary sets share the same valid cells, so their shares sum to 1.
  expect_equal(as_grid(shares[["veg_a__r25m"]] + shares[["veg_b__r25m"]]),
               ifelse(is.na(as_grid(veg)), NA, 1))
})

test_that("focal_valid_fractions gives one layer per radius", {
  fractions <- focal_valid_fractions(focal_test_mask(), radii_m = c(25, 50))
  expect_equal(names(fractions), c("r25m", "r50m"))
})
