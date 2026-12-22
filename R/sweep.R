# Definition sweep (v1, decided 2026-12-22; wiki Pipeline and roadmap,
# step 4). A sweep applies many RUI definitions to one level table (one zone
# set and composite) and keeps, per zone, kind and RUI type, how the area
# varies across definitions: mean, standard deviation, minimum, maximum and
# the share of definitions giving the type any area. It also keeps each
# definition's total area per kind and type over the whole study area. The
# area of every definition in every zone is summarised as the loop runs and
# never stored.
#
# Speed (option b, 2026-12-22): rui_type_area() takes 1-1.4 s per
# definition on London SE's 0.8 million rows, so 252 definitions on
# England's 40 million rows would take about 4.5 hours. Here the table is
# prepared once (integer zone index, plain level vectors) and each
# definition needs only vector comparisons and one grouped sum. The type
# order is written again below, as integer codes, rather than shared with
# settlement_type(), so that the test comparing the two (tests/testthat/
# test-sweep.R) checks one against the other; a change to type order must be
# made in both.

# Definition parameters a sweep can vary, each with its swept values from the
# config's neighbourhood settings (the values the level table was built for).
sweep_parameter_values <- function(neighbourhood) {
  nb <- neighbourhood
  list(
    reach_m = unlist(nb$reach_distance_m),
    min_settlement_ha = unlist(nb$classic_min_settlement_ha),
    large_patch_ha = c(0, unlist(nb$large_patch_ha)), # 0 = a patch of any size
    enclosure_min = unlist(nb$island$enclosure_min),
    floor_min = unlist(nb$island$floor_min),
    max_island_ha = unlist(nb$max_island_ha),
    town_ha = unlist(nb$isolated$town_min_ha),
    isolated_distance_m = unlist(nb$isolated$distance_m),
    share_min = unlist(nb$intermix$share_min),
    ratio_min = unlist(nb$intermix$ratio_min)
  )
}

# The definitions of a sweep for one composite: every combination of the
# swept values of parameters (names from sweep_parameter_values()), the
# other parameters at their defaults (default_definition()). Returns a
# tibble, one row per definition: definition (1, 2, ...), composite and one
# column per definition parameter (size_cuts_ha as a list column).
sweep_definitions <- function(neighbourhood, composite, parameters) {
  values <- sweep_parameter_values(neighbourhood)
  unknown <- setdiff(parameters, names(values))
  if (length(unknown) > 0) {
    stop("Parameters that cannot be swept: ", toString(unknown), ". Use any of ", toString(names(values)), ".")
  }
  default <- default_definition(neighbourhood, composite)
  grid <- do.call(tidyr::expand_grid, values[parameters])
  fixed <- default[setdiff(names(default), parameters)]
  fixed$size_cuts_ha <- list(fixed$size_cuts_ha)
  grid |>
    dplyr::cross_join(tibble::as_tibble(fixed)) |>
    dplyr::mutate(definition = dplyr::row_number(), .before = 1) |>
    dplyr::relocate("composite", .after = "definition")
}

# A level table as plain vectors for fast repeated typing: zone index into
# zone_ids, kind (1 settlement, 2 vegetation), area, and the level columns.
prepare_sweep_table <- function(table, id_field) {
  zone_ids <- unique(table[[id_field]])
  list(
    zone_ids = zone_ids,
    zone = match(table[[id_field]], zone_ids),
    kind = match(table$kind, SWEEP_KINDS),
    area = table$area_ha,
    levels = as.list(table[setdiff(names(table), c(id_field, "kind", "area_ha", "composite"))]),
    names = names(table)
  )
}

SWEEP_KINDS <- c("settlement", "vegetation")

# TRUE where x is TRUE, FALSE where it is FALSE or NA (as case_when() reads
# its conditions).
is_true <- function(x) !is.na(x) & x

# Type of each row under one definition's thresholds (definition_thresholds())
# as an index into RUI_TYPES, NA for rows with no type (out of reach). Same
# rules as typed_rows(), settlement_type() and rui_type_area(); later codes
# overwrite earlier ones, so they are set from the last type in type order to
# the first.
sweep_type_codes <- function(prepared, thresholds) {
  th <- thresholds
  lv <- prepared$levels
  settlement <- prepared$kind == 1L
  island_patch <- is_true(lv[[th$in_island_column]] == 1L)
  typed <- (settlement & is_true(lv$reach_L0 >= th$reach)) |
    (!settlement & (island_patch | is_true(lv$veg_reach >= th$reach)))

  town <- lv[[th$town_column]]
  isolated <- is_true(lv$size < th$isolated_size & town != LEVEL_TOO_LARGE & town >= th$isolated)
  if (th$nearby) isolated <- isolated & is_true(lv$nearby_far == 1L)

  code <- rep(match("not_rui", RUI_TYPES), length(typed))
  code[is_true(lv[[th$classic_column]] >= th$reach)] <- match("classic", RUI_TYPES)
  code[is_true(lv$share >= th$share & lv$ratio >= th$ratio) | is_true(lv$size < th$size)] <-
    match("intermix", RUI_TYPES)
  code[isolated] <- match("isolated", RUI_TYPES)
  code[is_true(lv[[th$island_column]] >= th$reach) | (!settlement & island_patch)] <- match("island", RUI_TYPES)
  code[!typed] <- NA_integer_
  code
}

# Area of each zone, kind and type under one definition, as a zone x
# (kind, type) matrix: column (kind - 1) * length(RUI_TYPES) + type.
sweep_definition_area <- function(prepared, thresholds) {
  code <- sweep_type_codes(prepared, thresholds)
  n_types <- length(RUI_TYPES)
  n_cells <- length(prepared$zone_ids) * length(SWEEP_KINDS) * n_types
  keep <- !is.na(code)
  # One group per zone, kind and type; rowsum() sums area by group in C.
  group <- (prepared$zone[keep] - 1L) * (length(SWEEP_KINDS) * n_types) +
    (prepared$kind[keep] - 1L) * n_types + code[keep]
  sums <- rowsum(prepared$area[keep], group, reorder = FALSE)
  area <- numeric(n_cells)
  area[as.integer(rownames(sums))] <- sums[, 1]
  matrix(area, ncol = length(SWEEP_KINDS) * n_types, byrow = TRUE)
}

# Long form of a zone x (kind, type) matrix: zone index, kind, type, value.
sweep_long <- function(matrix, value_name) {
  n_types <- length(RUI_TYPES)
  tibble::tibble(
    zone = rep(seq_len(nrow(matrix)), times = ncol(matrix)),
    kind = rep(rep(SWEEP_KINDS, each = n_types), each = nrow(matrix)),
    type = rep(rep(RUI_TYPES, times = length(SWEEP_KINDS)), each = nrow(matrix)),
    !!value_name := as.vector(matrix)
  )
}

# Sweep one level table (one zone set and composite).
#
# table: read_level_table() of one composite's file.
# island_sets, sweep, id_field: as rui_type_area().
# definitions: sweep_definitions() for the table's composite.
#
# Returns a list:
#   zones   tibble: composite, <id_field>, kind, type, n_definitions,
#           mean_ha, sd_ha (across definitions; 0 if one), min_ha, max_ha,
#           share_with_area (share of definitions giving the type any area
#           in the zone). Only zone, kind and type combinations with area
#           under some definition.
#   totals  tibble: composite, definition, kind, type, area_ha (summed over
#           all zones).
sweep_zone_set <- function(table, island_sets, definitions, sweep, id_field) {
  composite <- unique(table$composite)
  if (length(composite) != 1 || any(definitions$composite != composite)) {
    stop("The table and the definitions must be of one and the same composite.")
  }
  prepared <- prepare_sweep_table(table, id_field)
  columns <- length(SWEEP_KINDS) * length(RUI_TYPES)
  zeros <- matrix(0, nrow = length(prepared$zone_ids), ncol = columns)
  total <- zeros
  total_sq <- zeros
  with_area <- zeros
  low <- matrix(Inf, nrow = nrow(zeros), ncol = columns)
  high <- zeros
  totals <- vector("list", nrow(definitions))

  for (i in seq_len(nrow(definitions))) {
    definition <- as.list(definitions[i, ])
    definition$size_cuts_ha <- definition$size_cuts_ha[[1]]
    thresholds <- definition_thresholds(table[0, ], island_sets, definition, sweep)
    area <- sweep_definition_area(prepared, thresholds)
    total <- total + area
    total_sq <- total_sq + area^2
    with_area <- with_area + (area > 0)
    low <- pmin(low, area)
    high <- pmax(high, area)
    totals[[i]] <- tibble::tibble(
      definition = definition$definition,
      kind = rep(SWEEP_KINDS, each = length(RUI_TYPES)),
      type = rep(RUI_TYPES, times = length(SWEEP_KINDS)),
      area_ha = colSums(area)
    )
  }

  n <- nrow(definitions)
  # Variance from sums of areas and of squares; clamped at 0 against
  # rounding (n - 1 denominator: the spread of this set of definitions).
  variance <- if (n > 1) pmax((total_sq - total^2 / n) / (n - 1), 0) else zeros
  zones <- sweep_long(total / n, "mean_ha") |>
    dplyr::mutate(
      sd_ha = as.vector(sqrt(variance)),
      min_ha = as.vector(low),
      max_ha = as.vector(high),
      share_with_area = as.vector(with_area) / n
    ) |>
    dplyr::filter(.data$max_ha > 0) |>
    dplyr::mutate(
      composite = composite,
      !!id_field := prepared$zone_ids[.data$zone],
      n_definitions = n
    ) |>
    dplyr::select(
      "composite", dplyr::all_of(id_field), "kind", "type", "n_definitions",
      "mean_ha", "sd_ha", "min_ha", "max_ha", "share_with_area"
    )
  list(
    zones = zones,
    totals = dplyr::bind_rows(totals) |> dplyr::mutate(composite = composite, .before = 1)
  )
}
