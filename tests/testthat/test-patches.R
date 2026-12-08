# Tests for R/patches.R. Rasters are small, 25 m cells on BNG (one cell =
# 0.0625 ha). Class codes: 1 deciduous woodland, 2 coniferous woodland,
# 3 arable, 4 improved grassland, 14 freshwater, 20 urban.

# Enclosure of vegetation (class 4) for a class matrix, with settlement =
# built (20) patches of at least min_settlement_ha and barrier = water (14).
# Grids need at least 2 rows and columns: terra::focal() rejects rasters
# narrower than half its 3x3 window.
enclosure_grid <- function(m, min_settlement_ha = 0) {
  classes <- raster_from_matrix(m)
  settlement <- class_mask(classes, 20) |> settlement_mask(min_settlement_ha)
  vegetation_enclosure(
    vegetation_ids = class_mask(classes, 4) |> patch_ids(),
    settlement = settlement,
    barrier_mask = class_mask(classes, 14)
  ) |>
    as_grid()
}

# ---- patch_ids and patch_area ------------------------------------------------

test_that("patch_ids joins diagonal neighbours with 8 directions but not 4", {
  # Two built cells touching only at a corner.
  built <- raster_from_matrix(matrix(c(
    20, 4,
    4, 20
  ), nrow = 2, byrow = TRUE)) |>
    class_mask(20)

  expect_equal(terra::values(patch_ids(built), mat = FALSE) |> unique() |>
                 na.omit() |> length(), 1)
  expect_equal(terra::values(patch_ids(built, directions = 4), mat = FALSE) |>
                 unique() |> na.omit() |> length(), 2)
})

test_that("patch_area gives patch hectares on patch cells and NA elsewhere", {
  # A 3-cell patch, a 1-cell patch, a non-patch valid cell and NoData.
  built <- raster_from_matrix(matrix(c(
    20, 20, 4, 20,
    20, 4, NA, 4
  ), nrow = 2, byrow = TRUE)) |>
    class_mask(20)

  expect_equal(
    built |> patch_ids() |> patch_area() |> as_grid(),
    matrix(c(
      0.1875, 0.1875, NA, 0.0625,
      0.1875, NA, NA, NA
    ), nrow = 2, byrow = TRUE)
  )
})

test_that("patch_ids is all NA for a mask with no cells in the set", {
  built <- raster_from_matrix(matrix(c(4, 4, 4, NA), nrow = 2)) |> class_mask(20)

  expect_true(all(is.na(as_grid(patch_ids(built)))))
})

# ---- settlement_mask -----------------------------------------------------------

test_that("settlement_mask keeps built patches at or above the minimum size", {
  built <- raster_from_matrix(matrix(c(
    20, 20, 4, 20,
    20, 4, NA, 4
  ), nrow = 2, byrow = TRUE)) |>
    class_mask(20)

  # 0.1875 ha patch kept, 0.0625 ha patch dropped to 0, NoData stays NA.
  expect_equal(
    settlement_mask(built, min_settlement_ha = 0.1) |> as_grid(),
    matrix(c(
      1, 1, 0, 0,
      1, 0, NA, 0
    ), nrow = 2, byrow = TRUE)
  )
  # A minimum of 0 returns the built mask; the threshold is inclusive.
  expect_equal(as_grid(settlement_mask(built, 0)), as_grid(built))
  expect_equal(as_grid(settlement_mask(built, 0.0625)), as_grid(built))
})

# ---- vegetation_enclosure ------------------------------------------------------

test_that("enclosure leaves barrier sides out of the denominator", {
  # Settlement on three sides, water on the fourth: fully enclosed.
  enclosure <- enclosure_grid(matrix(c(
    20, 20, 20,
    20, 4, 14,
    20, 20, 20
  ), nrow = 3, byrow = TRUE))

  expect_equal(enclosure[2, 2], 1)
  # Non-vegetation cells are NA.
  expect_true(all(is.na(enclosure[-2, ])))
})

test_that("enclosure counts other valid land but not water or NoData", {
  # Two-cell patch in the middle row. Sides of (2,2): N and W settlement,
  # S arable (valid, outside the composite). Sides of (2,3): N water, S
  # NoData (both left out), E woodland (valid, outside the composite).
  # 2 settlement sides of 4 counted.
  enclosure <- enclosure_grid(matrix(c(
    20, 20, 14, 14,
    20, 4, 4, 1,
    3, 3, NA, NA
  ), nrow = 3, byrow = TRUE))

  expect_equal(enclosure[2, ], c(NA, 0.5, 0.5, NA))
  expect_true(all(is.na(enclosure[-2, ])))
})

test_that("enclosure is NA for a patch bordered only by barrier and NoData", {
  enclosure <- enclosure_grid(matrix(c(
    14, 14, NA,
    14, 4, NA,
    14, NA, NA
  ), nrow = 3, byrow = TRUE))

  expect_true(all(is.na(enclosure)))
})

test_that("enclosure ignores settlements below the minimum size", {
  # One built cell (0.0625 ha) bordering two sides of the patch: settlement
  # at 0 ha, other valid land at 1 ha. Other sides are on the raster edge.
  m <- matrix(c(
    4, 4,
    20, 4
  ), nrow = 2, byrow = TRUE)

  expect_equal(enclosure_grid(m, min_settlement_ha = 0)[1, 1], 1)
  expect_equal(enclosure_grid(m, min_settlement_ha = 1)[1, 1], 0)
})

test_that("vegetation_enclosure stops if vegetation overlaps settlement", {
  # Simulates a future grouping in which some built land (e.g. gardens) is
  # also vegetation: class 20 is in both the vegetation and built sets.
  classes <- raster_from_matrix(matrix(c(4, 20, 20, 4), nrow = 2))

  expect_error(
    vegetation_enclosure(
      vegetation_ids = class_mask(classes, c(4, 20)) |> patch_ids(),
      settlement = class_mask(classes, 20),
      barrier_mask = class_mask(classes, 14)
    ),
    "disjoint"
  )
})

test_that("enclosure ignores diagonal contact with settlement", {
  enclosure <- enclosure_grid(matrix(c(
    4, 1,
    1, 20
  ), nrow = 2, byrow = TRUE))

  expect_equal(enclosure[1, 1], 0)
})

test_that("enclosure is one value per patch, summed over its cells", {
  # L-shaped patch of 3 cells: perimeter sides inside the grid are 3 on
  # settlement (20) and 1 on arable (3).
  enclosure <- enclosure_grid(matrix(c(
    4, 4, 20,
    4, 20, 3,
    3, NA, NA
  ), nrow = 3, byrow = TRUE))

  # Sides: (1,1) none outside the patch within the grid; (1,2) E = 20,
  # S = 20; (2,1) E = 20, S = arable. 3 of 4, on every patch cell.
  patch_cells <- cbind(row = c(1, 1, 2), col = c(1, 2, 1))
  expect_equal(enclosure[patch_cells], rep(0.75, 3))
})

test_that("vegetation_enclosure rejects layers on different grids", {
  small <- raster_from_matrix(matrix(4, nrow = 2, ncol = 2))
  large <- raster_from_matrix(matrix(4, nrow = 3, ncol = 3))

  expect_error(
    vegetation_enclosure(patch_ids(class_mask(small, 4)),
                         class_mask(large, 20), class_mask(large, 14)),
    "same grid"
  )
})

# ---- patch_class_shares --------------------------------------------------------

test_that("patch_class_shares gives each group's share of every patch", {
  #    1  4  4 20
  #    3 NA 20 20
  #   20 20 20  2
  # Patch A: one woodland, two improved grassland, one arable cell.
  # Patch B: one coniferous cell.
  classes <- raster_from_matrix(matrix(c(
    1, 4, 4, 20,
    3, NA, 20, 20,
    20, 20, 20, 2
  ), nrow = 3, byrow = TRUE))
  ids <- class_mask(classes, c(1, 2, 3, 4)) |> patch_ids()
  groups <- list(deciduous_woodland = 1, coniferous_woodland = 2,
                 arable = 3, improved_grassland = 4)

  shares <- patch_class_shares(ids, classes, groups)
  id_grid <- as_grid(ids)

  expect_equal(names(shares), c("patch_id", names(groups)))
  expect_equal(nrow(shares), 2)
  patch_a <- shares |> dplyr::filter(patch_id == id_grid[1, 1])
  patch_b <- shares |> dplyr::filter(patch_id == id_grid[3, 4])
  expect_equal(unlist(patch_a[-1], use.names = FALSE), c(0.25, 0, 0.25, 0.5))
  expect_equal(unlist(patch_b[-1], use.names = FALSE), c(0, 1, 0, 0))
})

# ---- Pipeline helpers ----------------------------------------------------------

#    4 20 20  1
#    4 14 20  1
#    3  3  3 NA
helper_classes <- function() {
  raster_from_matrix(matrix(c(
    4, 20, 20, 1,
    4, 14, 20, 1,
    3, 3, 3, NA
  ), nrow = 3, byrow = TRUE))
}

test_that("settlement_masks gives one named layer per minimum size", {
  built <- class_mask(helper_classes(), 20)

  settlements <- settlement_masks(built, c(0, 1))

  expect_equal(names(settlements), c("settlement_0ha", "settlement_1ha"))
  expect_equal(as_grid(settlements[["settlement_1ha"]]),
               as_grid(settlement_mask(built, 1)))
})

test_that("patch_id_layers and patch_areas keep layer names", {
  masks <- class_masks(helper_classes(), list(veg_a = c(3, 4), veg_b = 1))

  ids <- patch_id_layers(masks)
  areas <- patch_areas(ids)

  expect_equal(names(ids), c("veg_a", "veg_b"))
  expect_equal(names(areas), c("veg_a", "veg_b"))
  # veg_a is one 5-cell patch (columns 1 and row 3 join).
  expect_equal(max(as_grid(areas[["veg_a"]]), na.rm = TRUE), 5 * 0.0625)
})

test_that("vegetation_enclosures gives one layer per composite and settlement size", {
  classes <- helper_classes()
  ids <- class_masks(classes, list(veg_a = c(3, 4), veg_b = 1)) |> patch_id_layers()
  settlements <- class_mask(classes, 20) |> settlement_masks(c(0, 1))
  barrier <- class_mask(classes, 14)

  enclosure <- vegetation_enclosures(ids, settlements, barrier)

  expect_equal(
    names(enclosure),
    c("veg_a__settlement_0ha", "veg_a__settlement_1ha",
      "veg_b__settlement_0ha", "veg_b__settlement_1ha")
  )
  expect_equal(
    as_grid(enclosure[["veg_b__settlement_0ha"]]),
    as_grid(vegetation_enclosure(ids[["veg_b"]], settlements[["settlement_0ha"]], barrier))
  )
})

test_that("patch_class_share_table stacks composites with a composite column", {
  classes <- helper_classes()
  ids <- class_masks(classes, list(veg_a = c(3, 4), veg_b = 1)) |> patch_id_layers()

  shares <- patch_class_share_table(ids, classes, list(arable = 3, improved = 4, wood = 1))

  expect_equal(names(shares), c("composite", "patch_id", "arable", "improved", "wood"))
  expect_equal(shares$composite, c("veg_a", "veg_b"))
  expect_equal(shares$arable, c(0.6, 0))
  expect_equal(shares$wood, c(0, 1))
})

test_that("check_subset returns values inside the allowed set and rejects others", {
  expect_equal(check_subset(c(5, 25), c(1, 5, 25)), c(5, 25))
  expect_error(check_subset(c(5, 10), c(1, 5, 25), what = "island sizes"), "island sizes.*10")
})
