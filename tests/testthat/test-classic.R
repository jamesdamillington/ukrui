# Tests for R/classic.R, on small synthetic tables shaped like the Python
# zone tables (zone_classic_levels.csv, zone_edge.csv).

# ---- classic_settlement_area -------------------------------------------------

classic_levels <- tibble::tribble(
  ~composite, ~LSOA21CD, ~min_settlement_ha, ~reach_m, ~large_patch_ha, ~settlement_ha,
  "veg_all", "a", 50, 100, 0, 1.0,
  "veg_all", "a", 50, 100, 50, 2.0,
  "veg_all", "a", 50, 100, 500, 4.0,
  "veg_all", "a", 50, 25, 500, 8.0, # another d
  "veg_all", "a", 20, 100, 500, 16.0, # another S
  "veg_all", "b", 50, 100, 0, 0.5,
  "veg_no_arable", "a", 50, 100, 50, 32.0 # another composite
)

test_that("classic_settlement_area sums the levels at or above L", {
  classic <- classic_settlement_area(
    classic_levels,
    reach_m = 100, min_settlement_ha = 50, large_patch_ha = 50, id_field = "LSOA21CD"
  )

  expect_equal(
    classic |> dplyr::filter(composite == "veg_all", LSOA21CD == "a") |> dplyr::pull(classic_ha),
    6.0 # 2 (L = 50) + 4 (L = 500); the 1 ha reaching only a smaller patch is left out
  )
  expect_equal(
    classic |> dplyr::filter(composite == "veg_no_arable") |> dplyr::pull(classic_ha),
    32.0
  )
  expect_false("b" %in% classic$LSOA21CD) # zone b reaches no patch of 50 ha
})

test_that("classic_settlement_area with L = 0 counts every patch in reach", {
  classic <- classic_settlement_area(
    classic_levels,
    reach_m = 100, min_settlement_ha = 50, large_patch_ha = 0, id_field = "LSOA21CD"
  ) |>
    dplyr::filter(composite == "veg_all")

  expect_equal(classic$classic_ha, c(7.0, 0.5))
})

test_that("classic_settlement_area refuses values not in the sweep", {
  expect_error(
    classic_settlement_area(
      classic_levels,
      reach_m = 60, min_settlement_ha = 50, large_patch_ha = 50, id_field = "LSOA21CD"
    ),
    "reach_m"
  )
})

# ---- edge_by_type --------------------------------------------------------------

zone_edge <- tibble::tribble(
  ~composite, ~LSOA21CD, ~min_settlement_ha, ~patch_id, ~edge_m,
  "veg_all", "a", 50, 1, 100, # faces an island
  "veg_all", "a", 50, 2, 200, # faces a large patch
  "veg_all", "a", 50, 3, 400, # faces a small patch
  "veg_all", "b", 50, 2, 25,
  "veg_all", "a", 20, 2, 800 # another S
)
patch_area <- tibble::tribble(
  ~composite, ~patch_id, ~area_ha,
  "veg_all", 1, 1000,
  "veg_all", 2, 600,
  "veg_all", 3, 10
)
islands <- tibble::tibble(composite = "veg_all", patch_id = 1)

test_that("edge_by_type classes edge by the vegetation patch it faces", {
  edge <- edge_by_type(
    zone_edge, patch_area, islands,
    min_settlement_ha = 50, large_patch_ha = 500, id_field = "LSOA21CD"
  )
  a <- edge |> dplyr::filter(LSOA21CD == "a")

  # Patch 1 is large too, but an island: its edge is island edge, not classic.
  expect_equal(a$island_edge_m, 100)
  expect_equal(a$classic_edge_m, 200)
  expect_equal(a$other_edge_m, 400)
  expect_equal(edge |> dplyr::filter(LSOA21CD == "b") |> dplyr::pull(classic_edge_m), 25)
})

test_that("edge_by_type with L = 0 counts edge facing any non-island patch as classic", {
  edge <- edge_by_type(
    zone_edge, patch_area, islands,
    min_settlement_ha = 50, large_patch_ha = 0, id_field = "LSOA21CD"
  ) |>
    dplyr::filter(LSOA21CD == "a")

  expect_equal(edge$classic_edge_m, 600)
  expect_equal(edge$other_edge_m, 0)
})

test_that("edge_by_type stops when a facing patch has no area", {
  expect_error(
    edge_by_type(
      zone_edge, dplyr::filter(patch_area, patch_id != 3), islands,
      min_settlement_ha = 50, large_patch_ha = 500, id_field = "LSOA21CD"
    ),
    "area"
  )
})
