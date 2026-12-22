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
#   isolated  in a settlement under the isolated maximum size (from the
#             size level, 2026-12-22) whose nearest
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

# Size thresholds of the level table's size column, sorted: the classic
# minimum settlement sizes S, the isolated maximum settlement size and every
# setting size cut (decided 2026-12-22). Mirrors ukrui.config.size_levels_ha(),
# which builds the table; both read the same config.
size_levels_ha <- function(neighbourhood) {
  setting <- neighbourhood$setting
  for (name in names(setting$default_size_cuts_ha)) {
    if (!setting$default_size_cuts_ha[[name]] %in% unlist(setting$size_cuts_ha[[name]])) {
      stop("default_size_cuts_ha ", name, " is not among size_cuts_ha ", name, ".")
    }
  }
  c(
    unlist(neighbourhood$classic_min_settlement_ha),
    neighbourhood$isolated$max_settlement_ha,
    unlist(setting$size_cuts_ha)
  ) |>
    as.numeric() |>
    unique() |>
    sort()
}

# Levels and columns a definition's tests compare with (see rui_type_area()
# and rui_setting_area()). Above-threshold levels count the swept values
# met, so meeting a value means a level of at least its position; town
# levels count the swept distances strictly exceeded.
definition_thresholds <- function(rows, island_sets, definition, sweep) {
  d <- definition
  classic_column <- paste0("reach_L", format(d$large_patch_ha, trim = TRUE))
  town_column <- paste0("town_", format(d$town_ha, trim = TRUE), "ha")
  for (column in c(classic_column, town_column)) {
    if (!column %in% names(rows)) stop("The level table has no column ", column, " (value not swept).")
  }
  island_column <- island_set_column(island_sets, d$composite, d$enclosure_min, d$floor_min,
                                     d$max_island_ha)
  list(
    reach = reach_level(d$reach_m, sweep$reach_m),
    # Size positions in the one size column: classic S and the isolated
    # maximum (settlements under it may be isolated).
    size = sweep_position(d$min_settlement_ha, sweep$size_ha, "min_settlement_ha"),
    isolated_size = sweep_position(d$isolated_max_ha, sweep$size_ha, "isolated_max_ha"),
    share = sweep_position(d$share_min, sweep$share_min, "share_min"),
    ratio = sweep_position(d$ratio_min, sweep$ratio_min, "ratio_min"),
    isolated = sweep_position(d$isolated_distance_m, sweep$isolated_distance_m, "isolated_distance_m"),
    nearby = isTRUE(d$nearby),
    classic_column = classic_column,
    town_column = town_column,
    island_column = island_column,
    in_island_column = sub("island_", "in_island_", island_column, fixed = TRUE)
  )
}

# The rows (of one composite) with a type under a definition: settlement cells
# within reach d of vegetation, and vegetation cells in an island patch or
# within d of settlement. Vegetation in reach has a nearest settlement cell
# (the table codes LEVEL_NO_SETTLEMENT only beyond the largest d); island
# vegetation beyond reach of settlement does not.
typed_rows <- function(rows, thresholds) {
  list(
    settlement = rows |>
      dplyr::filter(.data$kind == "settlement", .data$reach_L0 >= thresholds$reach),
    vegetation = rows |>
      dplyr::filter(
        .data$kind == "vegetation",
        .data[[thresholds$in_island_column]] == 1L | .data$veg_reach >= thresholds$reach
      )
  )
}

# Rows of one composite, refusing a composite the table does not have.
composite_rows <- function(level_table, composite) {
  rows <- level_table |> dplyr::filter(.data$composite == .env$composite)
  if (nrow(rows) == 0) stop("The level table has no rows for ", composite, ".")
  rows
}

# Type of each row from settlement levels (a settlement cell's own, or a
# vegetation cell's nearest settlement cell's), rule set (b): the four FC
# types in type order.
settlement_type <- function(rows, thresholds) {
  town <- rows[[thresholds$town_column]]
  # Isolated: small enough (under the isolated maximum size) and far from a
  # town. Since 2026-12-22 the town columns cover every settlement smaller
  # than the town, so the size limit is a test of its own.
  isolated <- rows$size < thresholds$isolated_size &
    town != LEVEL_TOO_LARGE & town >= thresholds$isolated
  if (thresholds$nearby) {
    isolated <- isolated & rows$nearby_far == 1L
  }
  dplyr::case_when(
    rows[[thresholds$island_column]] >= thresholds$reach ~ "island",
    isolated ~ "isolated",
    (rows$share >= thresholds$share & rows$ratio >= thresholds$ratio) |
      rows$size < thresholds$size ~ "intermix",
    rows[[thresholds$classic_column]] >= thresholds$reach ~ "classic",
    .default = "not_rui"
  )
}

# Area of each RUI type per zone, for settlement and vegetation, under one
# definition (rule set (b), the four FC types).
#
# level_table: read_level_table() of the composite's file(s).
# island_sets: the <composite>__island_sets.csv tables (island set per
#   enclosure_min, floor_min, max_ha).
# definition: a named list with composite, reach_m, min_settlement_ha (S),
#   large_patch_ha (L; 0 = any patch), enclosure_min, floor_min,
#   max_island_ha, town_ha, isolated_distance_m, isolated_max_ha, nearby
#   (TRUE/FALSE), share_min, ratio_min (and size_cuts_ha, used by
#   rui_setting_area() only).
# sweep: the swept values the table was built with (level_sweep()).
# id_field: zone id column.
#
# Returns a tibble: composite, <id_field>, kind (settlement, vegetation),
# type (RUI_TYPES), area_ha. Combinations with no area have no row.
rui_type_area <- function(level_table, island_sets, definition, sweep, id_field) {
  rows <- composite_rows(level_table, definition$composite)
  thresholds <- definition_thresholds(rows, island_sets, definition, sweep)
  typed <- typed_rows(rows, thresholds)

  typed$settlement$type <- settlement_type(typed$settlement, thresholds)
  typed$vegetation$type <- dplyr::if_else(
    typed$vegetation[[thresholds$in_island_column]] == 1L, "island",
    settlement_type(typed$vegetation, thresholds)
  )

  dplyr::bind_rows(typed$settlement, typed$vegetation) |>
    dplyr::summarise(
      area_ha = sum(.data$area_ha),
      .by = dplyr::all_of(c("composite", id_field, "kind", "type"))
    )
}

# Rule set (c) (decided 2026-12-21, wiki RUI definition, Setting axis):
# form from the form tests only, crossed with setting.
FORMS <- c("enclosed", "interleaved", "edge", "none")
SIZE_CLASSES <- c("hamlet", "village", "town", "city")

# Form of each row from settlement levels, in order: enclosed (island
# test), interleaved (intermix share and edge ratio), edge (a vegetation
# patch of at least L within d), none. No size rule: size is the setting's.
settlement_form <- function(rows, thresholds) {
  dplyr::case_when(
    rows[[thresholds$island_column]] >= thresholds$reach ~ "enclosed",
    rows$share >= thresholds$share & rows$ratio >= thresholds$ratio ~ "interleaved",
    rows[[thresholds$classic_column]] >= thresholds$reach ~ "edge",
    .default = "none"
  )
}

# Size class from size levels, given the positions in the size column of
# the village, town and city cuts (each class starts at its cut).
# LEVEL_NO_SETTLEMENT gives NA.
size_class <- function(size, cut_positions) {
  dplyr::case_when(
    size == LEVEL_NO_SETTLEMENT ~ NA_character_,
    size >= cut_positions[["city"]] ~ "city",
    size >= cut_positions[["town"]] ~ "town",
    size >= cut_positions[["village"]] ~ "village",
    .default = "hamlet"
  )
}

# Remoteness from town levels: far if the nearest town lies beyond the
# isolated distance; a settlement of at least the town size
# (LEVEL_TOO_LARGE) is itself a town, so near. LEVEL_NO_SETTLEMENT gives NA.
remoteness <- function(town, isolated_level) {
  dplyr::case_when(
    town == LEVEL_NO_SETTLEMENT ~ NA_character_,
    town == LEVEL_TOO_LARGE ~ "near",
    town >= isolated_level ~ "far",
    .default = "near"
  )
}

# Area per zone of each form and setting (size class x remoteness), for
# settlement and vegetation, under one definition (rule set (c)).
#
# Arguments as rui_type_area(); the definition's size_cuts_ha (a named list:
# village, town, city, the minimum size of each class) and town_ha and
# isolated_distance_m (remoteness: far beyond this distance from a town of
# town_ha) set the setting. Vegetation takes its nearest settlement cell's
# setting and form; vegetation in an island patch is enclosed. Island
# vegetation beyond reach of any settlement has no nearest settlement, so its
# size class and remoteness are NA (the table does not record the enclosing
# settlement).
#
# Returns a tibble: composite, <id_field>, kind, form (FORMS), size_class
# (SIZE_CLASSES or NA), remoteness (near, far or NA), area_ha.
rui_setting_area <- function(level_table, island_sets, definition, sweep, id_field) {
  rows <- composite_rows(level_table, definition$composite)
  thresholds <- definition_thresholds(rows, island_sets, definition, sweep)
  typed <- typed_rows(rows, thresholds)
  cuts <- definition$size_cuts_ha
  cut_positions <- purrr::imap_int(
    list(village = cuts$village, town = cuts$town, city = cuts$city),
    \(cut, name) sweep_position(cut, sweep$size_ha, paste0("size_cuts_ha ", name))
  )

  label <- function(rows, form) {
    rows |>
      dplyr::mutate(
        form = form,
        size_class = size_class(.data$size, cut_positions),
        remoteness = remoteness(.data[[thresholds$town_column]], thresholds$isolated)
      )
  }
  settlement <- label(typed$settlement, settlement_form(typed$settlement, thresholds))
  vegetation <- label(
    typed$vegetation,
    dplyr::if_else(
      typed$vegetation[[thresholds$in_island_column]] == 1L, "enclosed",
      settlement_form(typed$vegetation, thresholds)
    )
  )

  dplyr::bind_rows(settlement, vegetation) |>
    dplyr::summarise(
      area_ha = sum(.data$area_ha),
      .by = dplyr::all_of(c("composite", id_field, "kind", "form", "size_class", "remoteness"))
    )
}

# The swept values the level table was built with, from the config's
# neighbourhood settings (read_run_config()$neighbourhood).
level_sweep <- function(neighbourhood) {
  list(
    reach_m = unlist(neighbourhood$reach_distance_m),
    size_ha = size_levels_ha(neighbourhood),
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
    isolated_max_ha = nb$isolated$max_settlement_ha,
    nearby = isTRUE(nb$isolated$nearby_settlement$use_by_default),
    share_min = nb$intermix$default$share_min,
    ratio_min = nb$intermix$default$ratio_min,
    size_cuts_ha = nb$setting$default_size_cuts_ha
  )
}
