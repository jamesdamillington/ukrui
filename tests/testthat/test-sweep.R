# Tests for R/sweep.R. The sweep's fast typing is checked against
# rui_type_area() (R/rui_types.R) on a random synthetic level table, for
# every definition of a small sweep, and its summaries against summaries of
# a plain loop over rui_type_area().

sweep <- list(
  reach_m = c(25, 50, 100), size_ha = c(20, 50, 100),
  isolated_distance_m = c(2000, 5000, 10000), share_min = c(0.5, 0.6), ratio_min = c(2, 3)
)
island_sets <- tibble::tribble(
  ~composite, ~enclosure_min, ~floor_min, ~max_ha, ~island_set,
  "veg", 0.75, 0, 2000, 1L,
  "veg", 0.8, 0, 2000, 2L
)
base_definition <- list(
  composite = "veg", reach_m = 50, min_settlement_ha = 50, large_patch_ha = 50,
  enclosure_min = 0.75, floor_min = 0, max_island_ha = 2000, town_ha = 200,
  isolated_distance_m = 5000, isolated_max_ha = 20, nearby = FALSE, share_min = 0.6, ratio_min = 2,
  size_cuts_ha = list(village = 20, town = 50, city = 100)
)

# A random level table: settlement rows have NA in the vegetation-only
# columns; levels cover every count and the special codes (TOO_LARGE for
# towns, NO_SETTLEMENT for vegetation beyond reach of settlement).
random_table <- function(n = 400, seed = 1) {
  set.seed(seed)
  kind <- sample(c("settlement", "vegetation"), n, replace = TRUE)
  veg <- kind == "vegetation"
  level <- function(max, extra = integer()) sample(c(0:max, extra), n, replace = TRUE)
  tibble::tibble(
    composite = "veg",
    LSOA21CD = sample(paste0("z", 1:6), n, replace = TRUE),
    kind = kind,
    reach_L0 = level(3, LEVEL_NO_SETTLEMENT),
    reach_L50 = level(3, LEVEL_NO_SETTLEMENT),
    size = level(3, LEVEL_NO_SETTLEMENT),
    town_200ha = level(3, c(LEVEL_TOO_LARGE, LEVEL_NO_SETTLEMENT)),
    nearby_far = level(1, LEVEL_NO_SETTLEMENT),
    share = level(2, LEVEL_NO_SETTLEMENT),
    ratio = level(2, LEVEL_NO_SETTLEMENT),
    island_1 = level(3, LEVEL_NO_SETTLEMENT),
    island_2 = level(3, LEVEL_NO_SETTLEMENT),
    veg_reach = dplyr::if_else(veg, level(3), NA_integer_),
    in_island_1 = dplyr::if_else(veg, level(1), NA_integer_),
    in_island_2 = dplyr::if_else(veg, level(1), NA_integer_),
    area_ha = round(runif(n, 0.01, 1), 4)
  )
}

# Definitions varying reach, S, enclosure, share and the nearby condition.
test_definitions <- function() {
  tidyr::expand_grid(
    reach_m = c(25, 50, 100), min_settlement_ha = c(20, 50), enclosure_min = c(0.75, 0.8),
    share_min = c(0.5, 0.6), nearby = c(FALSE, TRUE)
  ) |>
    dplyr::mutate(definition = dplyr::row_number()) |>
    purrr::pmap(\(...) utils::modifyList(base_definition, list(...)))
}

# rui_type_area() of every definition, with zero rows filled in: zone, kind
# and type combinations of any definition, for every definition.
loop_areas <- function(table, definitions) {
  definitions |>
    purrr::map(\(d) rui_type_area(table, island_sets, d, sweep, "LSOA21CD") |>
                 dplyr::mutate(definition = d$definition)) |>
    purrr::list_rbind() |>
    tidyr::complete(.data$definition, tidyr::nesting(composite, LSOA21CD, kind, type),
                    fill = list(area_ha = 0))
}

test_that("sweep typing gives rui_type_area()'s areas for every definition", {
  table <- random_table()
  prepared <- prepare_sweep_table(table, "LSOA21CD")
  for (d in test_definitions()) {
    thresholds <- definition_thresholds(table, island_sets, d, sweep)
    fast <- sweep_long(sweep_definition_area(prepared, thresholds), "area_ha") |>
      dplyr::filter(area_ha > 0) |>
      dplyr::transmute(LSOA21CD = prepared$zone_ids[zone], kind, type, area_ha) |>
      dplyr::arrange(LSOA21CD, kind, type)
    reference <- rui_type_area(table, island_sets, d, sweep, "LSOA21CD") |>
      dplyr::filter(area_ha > 0) |>
      dplyr::select(LSOA21CD, kind, type, area_ha) |>
      dplyr::arrange(LSOA21CD, kind, type)
    expect_equal(fast, reference, label = paste("definition", d$definition))
  }
})

test_that("sweep summaries equal summaries of a loop over rui_type_area()", {
  table <- random_table(seed = 2)
  definitions <- test_definitions()
  result <- sweep_zone_set(table, island_sets, tibble::as_tibble(purrr::list_transpose(definitions)) |>
                             dplyr::mutate(size_cuts_ha = list(base_definition$size_cuts_ha)),
                           sweep, "LSOA21CD")
  areas <- loop_areas(table, definitions)
  expected <- areas |>
    dplyr::summarise(
      n_definitions = dplyr::n(), mean_ha = mean(area_ha), sd_ha = stats::sd(area_ha),
      min_ha = min(area_ha), max_ha = max(area_ha), share_with_area = mean(area_ha > 0),
      .by = c(composite, LSOA21CD, kind, type)
    ) |>
    dplyr::arrange(LSOA21CD, kind, type)
  got <- result$zones |> dplyr::arrange(LSOA21CD, kind, type)

  expect_equal(nrow(got), nrow(expected)) # the same zone, kind and type combinations
  expect_equal(got$n_definitions, expected$n_definitions) # 48 definitions each
  expect_equal(got[c("mean_ha", "sd_ha", "min_ha", "max_ha", "share_with_area")],
               expected[c("mean_ha", "sd_ha", "min_ha", "max_ha", "share_with_area")])
  totals <- areas |> dplyr::summarise(area_ha = sum(area_ha), .by = c(definition, kind, type))
  joined <- dplyr::inner_join(result$totals, totals, by = c("definition", "kind", "type"))
  expect_equal(joined$area_ha.x, joined$area_ha.y) # per-definition totals over all zones
})

test_that("a hand-made case gives the expected spread", {
  # One classic settlement cell of 10 ha whose large patch lies 25-50 m away
  # (reach level 2): untyped at d = 25 m, classic at d = 50 m.
  table <- tibble::tibble(
    composite = "veg", LSOA21CD = "a", kind = "settlement", reach_L0 = 2L, reach_L50 = 2L, size = 3L,
    town_200ha = LEVEL_TOO_LARGE, nearby_far = 0L, share = 0L, ratio = 0L, island_1 = 0L, island_2 = 0L,
    veg_reach = NA_integer_, in_island_1 = NA_integer_, in_island_2 = NA_integer_, area_ha = 10
  )
  definitions <- tibble::tibble(definition = 1:2, reach_m = c(25, 50)) |>
    dplyr::cross_join(tibble::as_tibble(base_definition[setdiff(names(base_definition), "reach_m")] |>
                                          purrr::modify_at("size_cuts_ha", list)))
  result <- sweep_zone_set(table, island_sets, definitions, sweep, "LSOA21CD")

  classic <- result$zones |> dplyr::filter(type == "classic")
  expect_equal(classic$mean_ha, 5) # (0 + 10) / 2
  expect_equal(classic$sd_ha, sqrt(50)) # deviations of 5 and 5, n - 1 = 1: sqrt(25 + 25)
  expect_equal(c(classic$min_ha, classic$max_ha), c(0, 10))
  expect_equal(classic$share_with_area, 0.5) # one of two definitions
  expect_equal(nrow(result$zones), 1) # no other type has area
  classic_totals <- result$totals |> dplyr::filter(kind == "settlement", type == "classic")
  expect_equal(classic_totals$area_ha, c(0, 10)) # definitions 1 and 2
})

test_that("sweep_definitions crosses the swept values and keeps the rest at defaults", {
  nb <- read_run_config(testthat::test_path("..", "..", "config", "config.yml"))$neighbourhood
  definitions <- sweep_definitions(nb, "veg_all", c("reach_m", "min_settlement_ha", "enclosure_min", "share_min"))

  expect_equal(nrow(definitions), 7 * 3 * 3 * 4) # 252: the swept values of the config
  expect_equal(definitions$definition, 1:252)
  expect_true(all(definitions$large_patch_ha == nb$default_large_patch_ha)) # not swept: default
  expect_equal(definitions$size_cuts_ha[[1]], nb$setting$default_size_cuts_ha)
  expect_error(sweep_definitions(nb, "veg_all", c("reach_m", "colour")), "cannot be swept: colour")
})
