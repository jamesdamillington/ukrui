# RUI types per zone for one definition, from the level table (option B,
# decided 2026-12-21; wiki Pipeline and roadmap, "Zone summaries"). The
# Python rule level_table writes, per composite, the area of each
# combination of test levels in each zone (ukrui.levels): a level counts how
# many of the swept thresholds a cell passes. Here a definition picks one
# value per parameter, each test becomes a comparison of a level with that
# value's position in the sweep, and type order assigns each row a type.
#
# Type order (decided 2026-12-16 and 2026-12-18, as analysis/map_rui_types.py):
# a settlement cell within surface reach d of vegetation is
#   island    within d of an interface island patch;
#   isolated  in a settlement under the isolated maximum size whose nearest
#             town of town_ha lies more than isolated_distance_m away (and,
#             if nearby is TRUE, no settlement of the nearby size within its
#             distance);
#   intermix  vegetation share and edge ratio at least share_min and
#             ratio_min, or a settlement under the classic minimum size S;
#   classic   within d of a vegetation patch of at least L ha;
#   not_rui   none of these (a diagnostic, not an RUI type).
# A vegetation cell in an island patch is island; otherwise, if settlement
# lies within d, it takes the type of its nearest settlement cell. Cells out
# of reach get no row.

# Codes the level table uses besides counts (ukrui.levels).
LEVEL_TOO_LARGE <- 254L
LEVEL_NO_SETTLEMENT <- 255L

RUI_TYPES <- c("island", "isolated", "intermix", "classic", "not_rui")

# Read the level table Parquet files of several composites into one tibble.
read_level_table <- function(paths) {
  paths |>
    purrr::map(arrow::read_parquet) |>
    purrr::list_rbind() |>
    tibble::as_tibble()
}

# Position of value in a sweep, sorted increasingly (1 = smallest). Values
# outside the sweep would silently match nothing, so they are refused.
sweep_position <- function(value, swept, name) {
  position <- match(value, sort(unique(swept)))
  if (is.na(position)) {
    stop(name, " = ", value, " is not in the sweep (", toString(sort(swept)), ").")
  }
  position
}

# Level a cell needs to be within reach d: distance levels count the swept
# d values at or above the distance, so within d means at least as many as
# there are swept values from d upwards.
reach_level <- function(reach_m, swept) {
  length(swept) - sweep_position(reach_m, swept, "reach_m") + 1L
}

# The island set column (island_<k>) of one composite and parameter set.
island_set_column <- function(island_sets, composite, enclosure_min, floor_min, max_island_ha) {
  k <- island_sets |>
    dplyr::filter(
      .data$composite == .env$composite,
      dplyr::near(.data$enclosure_min, .env$enclosure_min),
      dplyr::near(.data$floor_min, .env$floor_min),
      dplyr::near(.data$max_ha, .env$max_island_ha)
    ) |>
    dplyr::pull("island_set")
  if (length(k) != 1) {
    stop("No single island set for ", composite, " with enclosure ", enclosure_min, ", floor ",
         floor_min, " and maximum ", max_island_ha, " ha.")
  }
  paste0("island_", k)
}

# Type of each row from settlement levels (a settlement cell's own, or a
# vegetation cell's nearest settlement cell's). Thresholds are levels (see
# rui_type_area()); island_column names the island reach column.
settlement_type <- function(rows, thresholds, island_column) {
  town <- rows[[thresholds$town_column]]
  isolated <- town != LEVEL_TOO_LARGE & town >= thresholds$isolated
  if (thresholds$nearby) {
    isolated <- isolated & rows$nearby_far == 1L
  }
  dplyr::case_when(
    rows[[island_column]] >= thresholds$reach ~ "island",
    isolated ~ "isolated",
    (rows$share >= thresholds$share & rows$ratio >= thresholds$ratio) |
      rows$size < thresholds$size ~ "intermix",
    rows[[thresholds$classic_column]] >= thresholds$reach ~ "classic",
    .default = "not_rui"
  )
}

# Area of each RUI type per zone, for settlement and vegetation, under one
# definition.
#
# level_table: read_level_table() of the composite's file(s).
# island_sets: the <composite>__island_sets.csv tables (island set per
#   enclosure_min, floor_min, max_ha).
# definition: a named list with composite, reach_m, min_settlement_ha (S),
#   large_patch_ha (L; 0 = any patch), enclosure_min, floor_min,
#   max_island_ha, town_ha, isolated_distance_m, nearby (TRUE/FALSE),
#   share_min, ratio_min.
# sweep: the swept values the table was built with, a named list with
#   reach_m, min_settlement_ha, isolated_distance_m, share_min, ratio_min
#   (config neighbourhood: reach_distance_m, classic_min_settlement_ha,
#   isolated: distance_m, intermix: share_min, ratio_min).
# id_field: zone id column.
#
# Returns a tibble: composite, <id_field>, kind (settlement, vegetation),
# type (RUI_TYPES), area_ha. Combinations with no area have no row.
rui_type_area <- function(level_table, island_sets, definition, sweep, id_field) {
  d <- definition
  rows <- level_table |> dplyr::filter(.data$composite == d$composite)
  if (nrow(rows) == 0) stop("The level table has no rows for ", d$composite, ".")

  classic_column <- paste0("reach_L", format(d$large_patch_ha, trim = TRUE))
  town_column <- paste0("town_", format(d$town_ha, trim = TRUE), "ha")
  for (column in c(classic_column, town_column)) {
    if (!column %in% names(rows)) stop("The level table has no column ", column, " (value not swept).")
  }
  island_column <- island_set_column(island_sets, d$composite, d$enclosure_min, d$floor_min,
                                     d$max_island_ha)
  thresholds <- list(
    reach = reach_level(d$reach_m, sweep$reach_m),
    # Above-threshold levels count the swept values met, so meeting a value
    # means a level of at least its position.
    size = sweep_position(d$min_settlement_ha, sweep$min_settlement_ha, "min_settlement_ha"),
    share = sweep_position(d$share_min, sweep$share_min, "share_min"),
    ratio = sweep_position(d$ratio_min, sweep$ratio_min, "ratio_min"),
    # Town levels count the swept distances strictly exceeded.
    isolated = sweep_position(d$isolated_distance_m, sweep$isolated_distance_m, "isolated_distance_m"),
    nearby = isTRUE(d$nearby),
    classic_column = classic_column,
    town_column = town_column
  )

  settlement <- rows |>
    dplyr::filter(.data$kind == "settlement", .data$reach_L0 >= thresholds$reach)
  settlement$type <- settlement_type(settlement, thresholds, island_column)

  in_island_column <- sub("island_", "in_island_", island_column, fixed = TRUE)
  vegetation <- rows |>
    dplyr::filter(
      .data$kind == "vegetation",
      .data[[in_island_column]] == 1L | .data$veg_reach >= thresholds$reach
    )
  # Vegetation in reach has a nearest settlement cell (the table codes
  # LEVEL_NO_SETTLEMENT only beyond the largest d).
  vegetation$type <- dplyr::if_else(
    vegetation[[in_island_column]] == 1L, "island",
    settlement_type(vegetation, thresholds, island_column)
  )

  dplyr::bind_rows(settlement, vegetation) |>
    dplyr::summarise(
      area_ha = sum(.data$area_ha),
      .by = dplyr::all_of(c("composite", id_field, "kind", "type"))
    )
}

# The swept values the level table was built with, from the config's
# neighbourhood settings (read_run_config()$neighbourhood).
level_sweep <- function(neighbourhood) {
  list(
    reach_m = unlist(neighbourhood$reach_distance_m),
    min_settlement_ha = unlist(neighbourhood$classic_min_settlement_ha),
    isolated_distance_m = unlist(neighbourhood$isolated$distance_m),
    share_min = unlist(neighbourhood$intermix$share_min),
    ratio_min = unlist(neighbourhood$intermix$ratio_min)
  )
}

# The default RUI definition of one composite, from the config's defaults
# (all provisional until the fire sweep). Change single values with
# utils::modifyList() to build other definitions.
default_definition <- function(neighbourhood, composite) {
  nb <- neighbourhood
  list(
    composite = composite,
    reach_m = nb$default_reach_distance_m,
    min_settlement_ha = nb$default_classic_min_settlement_ha,
    large_patch_ha = nb$default_large_patch_ha,
    enclosure_min = nb$island$default$enclosure_min,
    floor_min = nb$island$default$floor_min,
    max_island_ha = nb$island$default$max_ha,
    town_ha = nb$isolated$default_town_min_ha,
    isolated_distance_m = nb$isolated$default_distance_m,
    nearby = isTRUE(nb$isolated$nearby_settlement$use_by_default),
    share_min = nb$intermix$default$share_min,
    ratio_min = nb$intermix$default$ratio_min
  )
}
