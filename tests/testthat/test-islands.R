# Tests for R/islands.R. The cases mirror tests/python/test_islands.py, so
# the R port and ukrui.islands are held to the same behaviour.

params <- list(settlement_ha = 5, enclosure_min = 0.75, floor_min = 0.25, max_ha = 2500)

# Island table from (patch_id, area_ha, settlement, other, road_vegetation,
# barrier) rows.
sides_table <- function(...) {
  rows <- list(...)
  tibble::tibble(
    composite = "veg",
    min_settlement_ha = 5,
    patch_id = purrr::map_dbl(rows, 1),
    area_ha = purrr::map_dbl(rows, 2),
    settlement_sides = purrr::map_dbl(rows, 3),
    minor_built_sides = 0,
    other_sides = purrr::map_dbl(rows, 4),
    road_vegetation_sides = purrr::map_dbl(rows, 5),
    barrier_sides = purrr::map_dbl(rows, 6)
  )
}

# Road pairs from (patch_id, across_patch_id, sides), listed both ways as
# the pipeline writes them.
pairs_table <- function(...) {
  rows <- list(...)
  one_way <- tibble::tibble(
    patch_id = purrr::map_dbl(rows, 1),
    across_patch_id = purrr::map_dbl(rows, 2),
    sides = purrr::map_dbl(rows, 3)
  )
  back <- dplyr::rename(one_way, patch_id = across_patch_id, across_patch_id = patch_id)
  dplyr::bind_rows(one_way, back) |>
    dplyr::mutate(composite = "veg", min_settlement_ha = 5)
}

island_ids <- function(sides, pairs, ...) {
  args <- utils::modifyList(params, list(...))
  rlang::exec(island_patches, sides, pairs, !!!args)$patch_id
}

test_that("a park cut in two by a road is judged whole", {
  # Each half has town on 6 of 10 sides and the other half across the road
  # on 4: 0.6 on its own, but the group has town on all its outer sides.
  sides <- sides_table(c(1, 100, 6, 0, 4, 0), c(2, 100, 6, 0, 4, 0))
  expect_equal(island_ids(sides, pairs_table(c(1, 2, 4))), c(1, 2))
})

test_that("a strip facing countryside across a bypass is not an island", {
  # Strip 2 alone: town on 6 of 10 sides, 0.6 < 0.75. With countryside 3
  # across the road: town 16 / (16 + 50 open) = 0.24, and 5,100 ha > 2,500.
  sides <- sides_table(c(3, 5000, 10, 50, 4, 0), c(2, 100, 6, 0, 4, 0))
  expect_length(island_ids(sides, pairs_table(c(2, 3, 4))), 0)
})

test_that("a chain across roads that reaches the countryside is one group", {
  # 1 alone 0.6, 2 alone 6 / 14 = 0.43; the chain 1-2-3 has town 22 / (22 +
  # 50 open) = 0.31 and 5,200 ha, so none is an island.
  sides <- sides_table(c(1, 100, 6, 0, 4, 0), c(2, 100, 6, 0, 8, 0), c(3, 5000, 10, 50, 4, 0))
  expect_length(island_ids(sides, pairs_table(c(1, 2, 4), c(2, 3, 4))), 0)
})

test_that("a patch that is an island on its own stays one whatever its group", {
  # 1 alone: town 36 / 40 = 0.9 (road sides open), floor 0.9; its group
  # with countryside 3 fails, but passing alone is enough.
  sides <- sides_table(c(1, 100, 36, 0, 4, 0), c(3, 5000, 10, 50, 4, 0))
  expect_equal(island_ids(sides, pairs_table(c(1, 3, 4))), 1)
})

test_that("group area is the sum of its members", {
  # The pair is fully enclosed (town 12 / 12) but covers 300 + 300 = 600 ha.
  sides <- sides_table(c(1, 300, 6, 0, 4, 0), c(2, 300, 6, 0, 4, 0))
  pairs <- pairs_table(c(1, 2, 4))
  expect_length(island_ids(sides, pairs, max_ha = 500), 0) # 600 > 500
  expect_equal(island_ids(sides, pairs, max_ha = 600), c(1, 2)) # 600 <= 600
})

test_that("groups follow the floor", {
  # Enclosed by town apart from water: enclosure 12 / 12 = 1 (water left
  # out), but floor 12 / (12 + 40) = 0.23 < 0.25.
  sides <- sides_table(c(1, 100, 6, 0, 4, 20), c(2, 100, 6, 0, 4, 20))
  expect_length(island_ids(sides, pairs_table(c(1, 2, 4))), 0)
})

test_that("without road pairs, road vegetation sides are open land", {
  # Town 6 / (6 + 4 road sides as open) = 0.6 < 0.75.
  expect_length(island_ids(sides_table(c(2, 100, 6, 0, 4, 0)), NULL), 0)
})

test_that("composites are kept apart, even with the same patch ids", {
  # Patch 1 of another composite is countryside; it must not join veg's pair.
  sides <- sides_table(c(1, 100, 6, 0, 4, 0), c(2, 100, 6, 0, 4, 0)) |>
    dplyr::bind_rows(sides_table(c(1, 5000, 10, 50, 4, 0)) |> dplyr::mutate(composite = "other"))
  pairs <- pairs_table(c(1, 2, 4))

  islands <- rlang::exec(island_patches, sides, pairs, !!!params)

  # Only veg's pair (enclosed, 200 ha) is an island; "other" patch 1 is not.
  expect_equal(islands$composite, c("veg", "veg"))
  expect_equal(islands$patch_id, c(1, 2))
})

test_that("patches bordered only by barrier fail", {
  # No town or open side, so enclosure is undefined (0 / 0): not an island.
  expect_length(island_ids(sides_table(c(1, 10, 0, 0, 0, 12)), NULL), 0)
})
