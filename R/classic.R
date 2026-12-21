# Classic interface and urban edge per zone for one RUI definition, from the
# Python zone tables (rules zone_classic and zone_edge; wiki Pipeline and
# roadmap, "Zone summaries"). Both count cells, not patches (decided
# 2026-12-21). Type order (island, isolated, intermix before classic) is not
# applied here: classic_settlement_area() is the classic test alone.

# Classic settlement area per zone: settlement in patches of at least S
# (min_settlement_ha) within surface reach d (reach_m) of a vegetation patch
# of at least L ha (large_patch_ha; 0 = any patch).
#
# classic_levels is zone_classic_levels.csv: each row is the settlement area
# whose largest patch size within d is large_patch_ha, so classic under L is
# the sum of the rows at or above L.
#
# Returns a tibble: composite, <id_field>, classic_ha. Zones with no classic
# settlement have no row.
classic_settlement_area <- function(classic_levels, reach_m, min_settlement_ha,
                                    large_patch_ha, id_field) {
  # Values outside the sweep would silently give no rows, so refuse them.
  check_swept <- function(value, column) {
    if (!value %in% classic_levels[[column]]) {
      stop(column, " = ", value, " is not in the swept values of the classic table.")
    }
  }
  check_swept(reach_m, "reach_m")
  check_swept(min_settlement_ha, "min_settlement_ha")
  check_swept(large_patch_ha, "large_patch_ha")

  classic_levels |>
    dplyr::filter(
      .data$reach_m == .env$reach_m,
      .data$min_settlement_ha == .env$min_settlement_ha,
      .data$large_patch_ha >= .env$large_patch_ha
    ) |>
    dplyr::summarise(
      classic_ha = sum(.data$settlement_ha),
      .by = dplyr::all_of(c("composite", id_field))
    )
}

# Urban edge per zone, classed by the vegetation patch it faces (decided
# 2026-12-21): island edge if the patch is an island under the definition,
# classic edge if it is at least L ha (large_patch_ha; 0 = any patch) and
# not an island, other edge otherwise (small non-island patches).
#
# zone_edge is zone_edge.csv (edge in metres per zone and facing patch, for
# settlement patches of at least S). patch_area gives each vegetation
# patch's area (composite, patch_id, area_ha; e.g. distinct rows of
# vegetation_patch_sides). islands lists the island patches of the
# definition (composite, patch_id), from the island rule.
#
# Returns a tibble: composite, <id_field>, island_edge_m, classic_edge_m,
# other_edge_m. Divide by zone_settlement_area.csv for edge per settlement
# area.
edge_by_type <- function(zone_edge, patch_area, islands, min_settlement_ha,
                         large_patch_ha, id_field) {
  patch_area <- dplyr::distinct(patch_area, .data$composite, .data$patch_id, .data$area_ha)
  island_keys <- islands |>
    dplyr::distinct(.data$composite, .data$patch_id) |>
    dplyr::mutate(island = TRUE)

  edge <- zone_edge |>
    dplyr::filter(.data$min_settlement_ha == .env$min_settlement_ha) |>
    dplyr::left_join(patch_area, by = c("composite", "patch_id")) |>
    dplyr::left_join(island_keys, by = c("composite", "patch_id"))
  if (anyNA(edge$area_ha)) {
    stop("Some facing patches have no area in patch_area; check the composite and patch ids.")
  }

  edge |>
    dplyr::mutate(
      island = dplyr::coalesce(.data$island, FALSE),
      edge_type = dplyr::case_when(
        .data$island ~ "island",
        .data$area_ha >= .env$large_patch_ha ~ "classic",
        .default = "other"
      ) |>
        factor(levels = c("island", "classic", "other"))
    ) |>
    dplyr::summarise(
      edge_m = sum(.data$edge_m),
      .by = dplyr::all_of(c("composite", id_field, "edge_type"))
    ) |>
    # Every type gets a column, zero when a zone has none.
    tidyr::pivot_wider(
      names_from = "edge_type", values_from = "edge_m",
      names_glue = "{edge_type}_edge_m", names_expand = TRUE, values_fill = 0
    )
}
