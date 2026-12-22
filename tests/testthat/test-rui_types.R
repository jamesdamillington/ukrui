# Tests for R/rui_types.R, on a small synthetic level table shaped like the
# Python level table (outputs/<run>/level_table/<composite>.parquet).

sweep <- list(
  # size_ha: the size column's thresholds (classic S, isolated maximum and
  # setting cuts together; here 20 ha is all three kinds).
  reach_m = c(25, 50, 100), size_ha = c(20, 50, 100),
  isolated_distance_m = c(2000, 5000, 10000), share_min = c(0.5, 0.6), ratio_min = c(2, 3)
)

definition <- list(
  composite = "veg", reach_m = 50, min_settlement_ha = 50, large_patch_ha = 50,
  enclosure_min = 0.75, floor_min = 0, max_island_ha = 2000, town_ha = 200,
  isolated_distance_m = 5000, isolated_max_ha = 20, nearby = FALSE, share_min = 0.6, ratio_min = 2,
  size_cuts_ha = list(village = 20, town = 50, city = 100)
)

island_sets <- tibble::tribble(
  ~composite, ~enclosure_min, ~floor_min, ~max_ha, ~island_set,
  "veg", 0.75, 0, 2000, 1L,
  "veg", 0.8, 0, 2000, 2L
)

# A settlement row that passes only the classic test at d = 50 m, L = 50 ha
# (reach levels: 3 = within 25 m, 2 = within 50 m, 1 = within 100 m; size 3
# = at least 100 ha; town level TOO_LARGE = itself a town).
base <- list(
  composite = "veg", LSOA21CD = "a", kind = "settlement", reach_L0 = 3L, reach_L50 = 3L,
  size = 3L, town_200ha = LEVEL_TOO_LARGE, nearby_far = 0L, share = 0L, ratio = 0L,
  island_1 = 0L, island_2 = 0L, veg_reach = NA_integer_, in_island_1 = NA_integer_,
  in_island_2 = NA_integer_, area_ha = 0
)
row <- function(area_ha, ...) tibble::as_tibble(utils::modifyList(base, list(area_ha = area_ha, ...)))
no_settlement <- list(
  reach_L0 = LEVEL_NO_SETTLEMENT, reach_L50 = LEVEL_NO_SETTLEMENT, size = LEVEL_NO_SETTLEMENT,
  town_200ha = LEVEL_NO_SETTLEMENT, nearby_far = LEVEL_NO_SETTLEMENT, share = LEVEL_NO_SETTLEMENT,
  ratio = LEVEL_NO_SETTLEMENT, island_1 = LEVEL_NO_SETTLEMENT, island_2 = LEVEL_NO_SETTLEMENT
)

level_table <- dplyr::bind_rows(
  row(1, island_1 = 2L, size = 0L, town_200ha = 2L), # island beats isolated
  row(2, size = 0L, town_200ha = 2L, share = 2L, ratio = 1L), # isolated (under 20 ha, far) beats intermix
  row(4, share = 2L, ratio = 1L), # intermix by share and ratio
  row(8, size = 1L, town_200ha = 2L), # far from a town but 20-50 ha: not isolated; intermix, under S
  row(16), # classic
  row(32, reach_L50 = 1L), # no 50 ha patch within 50 m: not RUI
  row(64, reach_L0 = 1L, reach_L50 = 1L), # beyond 50 m of vegetation: no row
  # Vegetation: in an island patch but beyond reach of settlement.
  do.call(row, c(list(area_ha = 128, kind = "vegetation", veg_reach = 0L, in_island_1 = 1L,
                      in_island_2 = 0L), no_settlement)),
  # Vegetation within 50 m of a classic settlement cell, and one beyond it.
  row(256, kind = "vegetation", veg_reach = 2L, in_island_1 = 0L, in_island_2 = 0L),
  row(512, kind = "vegetation", veg_reach = 1L, in_island_1 = 0L, in_island_2 = 0L)
)

areas <- function(result) {
  result |>
    dplyr::arrange(kind, type) |>
    dplyr::mutate(key = paste(kind, type)) |>
    dplyr::select(key, area_ha) |>
    tibble::deframe()
}

test_that("rui_type_area applies type order and reach to settlement and vegetation", {
  result <- rui_type_area(level_table, island_sets, definition, sweep, "LSOA21CD")

  # Areas are powers of 2, so each total shows which rows it holds:
  # intermix 12 = rows 3 (4) + 4 (8); row 7 (64, beyond 50 m) and row 10
  # (512, vegetation beyond 50 m of settlement) get no type.
  expect_equal(areas(result), c(
    "settlement classic" = 16, "settlement intermix" = 12, "settlement island" = 1,
    "settlement isolated" = 2, "settlement not_rui" = 32,
    "vegetation classic" = 256, "vegetation island" = 128
  ))
})

test_that("the nearby condition and the island set change the types", {
  nearby <- rui_type_area(level_table, island_sets, utils::modifyList(definition, list(nearby = TRUE)),
                          sweep, "LSOA21CD")
  # Row 2 has a settlement of the nearby size close by: intermix, not isolated.
  expect_false("settlement isolated" %in% names(areas(nearby)))
  expect_equal(areas(nearby)[["settlement intermix"]], 14) # rows 2 (2) + 3 (4) + 4 (8)

  stricter <- rui_type_area(level_table, island_sets,
                            utils::modifyList(definition, list(enclosure_min = 0.8)), sweep, "LSOA21CD")
  # No island under set 2: row 1 is isolated; the island vegetation is out of reach.
  expect_equal(areas(stricter)[["settlement isolated"]], 3) # rows 1 (1) + 2 (2)
  expect_false(any(grepl("island", names(areas(stricter)))))
})

test_that("a longer reach brings in more cells", {
  result <- rui_type_area(level_table, island_sets, utils::modifyList(definition, list(reach_m = 100)),
                          sweep, "LSOA21CD")
  # At 100 m, row 7 is in reach (classic: its 50 ha patch is within 100 m),
  # row 6 is classic too, and the vegetation at level 1 joins.
  expect_equal(areas(result)[["settlement classic"]], 16 + 32 + 64) # rows 5, 6, 7
  expect_equal(areas(result)[["vegetation classic"]], 256 + 512) # rows 9, 10
})

test_that("values outside the sweep and unknown composites are refused", {
  # 75 m is not in this sweep (25, 50, 100); town size 300 ha has no column;
  # max 500 ha has no island set; composite x has no rows.
  expect_error(rui_type_area(level_table, island_sets, utils::modifyList(definition, list(reach_m = 75)),
                             sweep, "LSOA21CD"), "not in the sweep")
  expect_error(rui_type_area(level_table, island_sets, utils::modifyList(definition, list(town_ha = 300)),
                             sweep, "LSOA21CD"), "no column town_300ha")
  expect_error(rui_type_area(level_table, island_sets, utils::modifyList(definition, list(max_island_ha = 500)),
                             sweep, "LSOA21CD"), "No single island set")
  expect_error(rui_type_area(level_table, island_sets, utils::modifyList(definition, list(composite = "x")),
                             sweep, "LSOA21CD"), "no rows")
})

test_that("reach_level counts the swept d values from d upwards", {
  expect_equal(reach_level(25, c(100, 25, 50)), 3) # 25, 50 and 100 (order of the sweep does not matter)
  expect_equal(reach_level(100, c(25, 50, 100)), 1) # 100 only
})

test_that("default_definition and level_sweep read the config", {
  nb <- read_run_config(testthat::test_path("..", "..", "config", "config.yml"))$neighbourhood
  definition <- default_definition(nb, "veg_all")
  expect_named(definition, c("composite", "reach_m", "min_settlement_ha", "large_patch_ha", "enclosure_min",
                             "floor_min", "max_island_ha", "town_ha", "isolated_distance_m",
                             "isolated_max_ha", "nearby", "share_min", "ratio_min", "size_cuts_ha"))
  expect_false(any(purrr::map_lgl(definition, is.null)))
  sweep <- level_sweep(nb)
  # Every default is one of the swept values.
  expect_true(definition$reach_m %in% sweep$reach_m)
  expect_true(definition$min_settlement_ha %in% sweep$size_ha)
  expect_true(definition$isolated_max_ha %in% sweep$size_ha)
  expect_true(all(unlist(definition$size_cuts_ha) %in% sweep$size_ha))
  # The same thresholds as ukrui.config.size_levels_ha() gives for this config.
  expect_equal(sweep$size_ha, c(5, 10, 20, 50, 100, 200, 1000, 2000, 5000))
  expect_true(definition$isolated_distance_m %in% sweep$isolated_distance_m)
  expect_true(definition$share_min %in% sweep$share_min)
  expect_true(definition$ratio_min %in% sweep$ratio_min)
})

test_that("rui_setting_area crosses form with size class and remoteness", {
  result <- rui_setting_area(level_table, island_sets, definition, sweep, "LSOA21CD") |>
    dplyr::arrange(kind, form, size_class) |>
    dplyr::mutate(key = paste(kind, form, size_class, remoteness)) |>
    dplyr::select(key, area_ha) |>
    tibble::deframe()

  # Cuts village 20, town 50, city 100 ha (positions 1-3 in size_ha); far =
  # town level of at least 2 (beyond 5 km). No size rule in the form: row 4
  # (20-50 ha) is edge, where rule set (b) makes it intermix. Island
  # vegetation beyond reach has no nearest settlement, so no setting (NA).
  expect_equal(result, c(
    "settlement edge city near" = 16,          # row 5: large patch within d, size 3, itself a town
    "settlement edge village far" = 8,          # row 4: size 1, town level 2
    "settlement enclosed hamlet far" = 1,       # row 1: island test
    "settlement interleaved city near" = 4,     # row 3: share and ratio, size 3, itself a town
    "settlement interleaved hamlet far" = 2,    # row 2: share and ratio, size 0, town level 2
    "settlement none city near" = 32,           # row 6: no form test passed
    "vegetation edge city near" = 256,          # row 9: its nearest settlement's levels
    "vegetation enclosed NA NA" = 128           # row 8: island patch beyond reach of settlement
  ))
})

test_that("size_class and remoteness read the size and town levels", {
  positions <- c(village = 2L, town = 4L, city = 6L)
  # Levels count thresholds met: below the village cut is hamlet, and so on.
  expect_equal(size_class(c(0L, 1L, 2L, 3L, 4L, 6L, 9L, LEVEL_NO_SETTLEMENT), positions),
               c("hamlet", "hamlet", "village", "village", "town", "city", "city", NA))
  # Far from level 2 (the isolated distance's position); a town itself is near.
  expect_equal(remoteness(c(0L, 1L, 2L, 3L, LEVEL_TOO_LARGE, LEVEL_NO_SETTLEMENT), 2L),
               c("near", "near", "far", "far", "near", NA))
})

test_that("size_levels_ha refuses a default cut that is not swept", {
  nb <- read_run_config(testthat::test_path("..", "..", "config", "config.yml"))$neighbourhood
  nb$setting$default_size_cuts_ha$village <- 30
  expect_error(size_levels_ha(nb), "village")
})
