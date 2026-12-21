# Interface island rule in R, a port of src/ukrui/islands.py for the
# definition sweep (wiki RUI definition, "Interface islands"). Applied to
# the island tables of the enclosure step: vegetation_patch_sides.csv
# (perimeter sides of each vegetation patch by what lies beyond them) and
# vegetation_patch_road_pairs.csv (which patch a side looks at across a
# major road).
#
# A patch is an island if it passes the island test on its own, with its
# road sides onto other vegetation counted as open land, or if its group
# does: patches joined across roads, directly or through a chain, tested as
# one patch with the road sides between members left out and areas summed
# (decided 2026-12-18). Tests in tests/testthat/test-islands.R mirror
# tests/python/test_islands.py.

# The island test: enclosure = enclosing / (enclosing + open) at least
# enclosure_min, floor = enclosing / all sides (barrier included) at least
# floor_min, and area at most max_ha. Units with no counted side (only
# barrier or NoData) fail.
island_test <- function(enclosing, open_sides, barrier, area_ha,
                        enclosure_min, floor_min, max_ha) {
  counted <- enclosing + open_sides
  enclosure <- dplyr::if_else(counted > 0, enclosing / counted, NA_real_)
  floor <- dplyr::if_else(counted + barrier > 0, enclosing / (counted + barrier), NA_real_)
  dplyr::coalesce(enclosure >= enclosure_min & floor >= floor_min & area_ha <= max_ha, FALSE)
}

# Island patches of every composite for one island definition.
#
# sides: vegetation_patch_sides (composite, min_settlement_ha, patch_id,
#   area_ha, settlement_sides, minor_built_sides, other_sides,
#   barrier_sides, road_vegetation_sides). Built land under the enclosing
#   settlement size (minor_built_sides) counts as open land.
# road_pairs: vegetation_patch_road_pairs (composite, min_settlement_ha,
#   patch_id, across_patch_id, sides), or NULL for no groups.
# settlement_ha: enclosing settlement size (island_min_settlement_ha).
# enclosure_min, floor_min, max_ha: the island parameters (config
#   neighbourhood: island).
#
# Returns a tibble (composite, patch_id) of island patches, sorted, for
# edge_by_type() and zone island area.
island_patches <- function(sides, road_pairs, settlement_ha,
                           enclosure_min, floor_min, max_ha) {
  patches <- sides |>
    dplyr::filter(.data$min_settlement_ha == .env$settlement_ha) |>
    dplyr::mutate(
      on_own = island_test(
        .data$settlement_sides,
        .data$minor_built_sides + .data$other_sides + .data$road_vegetation_sides,
        .data$barrier_sides, .data$area_ha, enclosure_min, floor_min, max_ha
      )
    )

  pairs <- if (is.null(road_pairs)) NULL else
    dplyr::filter(road_pairs, .data$min_settlement_ha == .env$settlement_ha)

  if (is.null(pairs) || nrow(pairs) == 0) {
    patches$in_island_group <- FALSE
  } else {
    # Groups are connected components of the graph of road pairs. Vertices
    # are "composite:patch_id", so composites never join. Every
    # road_vegetation side faces another member, so it drops out of the
    # group's sides.
    vertex <- function(composite, patch_id) paste(composite, patch_id, sep = ":")
    graph <- igraph::graph_from_data_frame(
      data.frame(
        from = vertex(pairs$composite, pairs$patch_id),
        to = vertex(pairs$composite, pairs$across_patch_id)
      ),
      directed = FALSE,
      vertices = data.frame(name = unique(c(
        vertex(patches$composite, patches$patch_id),
        vertex(pairs$composite, pairs$patch_id),
        vertex(pairs$composite, pairs$across_patch_id)
      )))
    )
    membership <- igraph::components(graph)$membership

    patches <- patches |>
      dplyr::mutate(group = membership[vertex(.data$composite, .data$patch_id)]) |>
      dplyr::mutate(
        in_island_group = island_test(
          sum(.data$settlement_sides),
          sum(.data$minor_built_sides) + sum(.data$other_sides),
          sum(.data$barrier_sides), sum(.data$area_ha),
          enclosure_min, floor_min, max_ha
        ),
        .by = "group"
      )
  }

  patches |>
    dplyr::filter(.data$on_own | .data$in_island_group) |>
    dplyr::select("composite", "patch_id") |>
    dplyr::arrange(.data$composite, .data$patch_id)
}
