# Patches: settlements and vegetation patches as connected groups of cells,
# with their area, vegetation enclosure by settlement, and class-group labels.
# Design and reasons in docs/wiki/RUI definition.md ("Neighbourhood stage").
# These functions return SpatRasters or tables and never write files.
#
# Conventions (in addition to those in R/neighbourhood.R):
#   - Patch id and patch attribute layers (area, enclosure) have values on
#     patch cells only and NA everywhere else, NoData included. Unlike masks
#     and distances, NA here does not mean NoData alone: use the matching
#     mask to tell "valid cell outside every patch" from NoData.
#   - Patch ids are arbitrary integers, stable only within one call. Compute ids once per mask and pass them to the other
#     functions, so that rasters and tables refer to the same patches.
#   - Connectivity (directions) is 8 by default (decided 2026-12-01, matches
#     landscapemetrics); it is an argument, not a sweep parameter.

# Patch id per cell of a mask: touching cells with value 1 share an id.
#
# mask is a mask as returned by class_mask() (1 / 0 / NA). Returns integer
# ids on mask cells; NA on all other cells.
#
# Uses landscapemetrics::get_patches() rather than terra::patches(), which
# finds the same patches but slows down far faster than the raster grows
# (on London built land, 0.9 s for 1M cells and 16 s for 4M; get_patches()
# took 0.1 s and 0.5 s, and 1.7 s for 16M; checked 2026-12-08 with terra
# 1.9-60 and landscapemetrics 2.2.1). get_patches() holds the whole layer
# in memory as a matrix (4 bytes per cell: about 2.4 GB for England).
patch_ids <- function(mask, directions = 8, name = "patch_id") {
  has_cells <- isTRUE(terra::global(mask, "max", na.rm = TRUE)[[1]] == 1)
  ids <- if (has_cells) {
    # class = 1 labels mask cells only; 0 and NoData cells come back NA.
    landscapemetrics::get_patches(mask, class = 1, directions = directions)[[1]][[1]]
  } else {
    # get_patches() errors on a mask with no cells in the set: no patches.
    terra::init(mask, NA_integer_)
  }
  names(ids) <- name
  ids
}

# Area of each cell's patch, in hectares, on patch cells; NA elsewhere.
#
# Uses the nominal cell area (transform = FALSE): with transform = TRUE,
# terra reprojects planar cells to longitude/latitude and returns their area
# on the ellipsoid, which on British National Grid differs slightly from
# 25 m x 25 m and would make thresholds depend on position.
patch_area <- function(patch_ids, name = "patch_area_ha") {
  cell_ha <- terra::cellSize(patch_ids, unit = "ha", transform = FALSE)
  area <- terra::zonal(cell_ha, patch_ids, fun = "sum", as.raster = TRUE)
  names(area) <- name
  area
}

# Mask of built cells that belong to a settlement of at least
# min_settlement_ha (sweep candidates 0, 1, 5, 25 ha).
#
# built_mask is the built mask (1 / 0 / NA). Returns 1 for cells in large
# enough built patches, 0 for other valid cells (including smaller built
# patches), NA for NoData. A minimum of 0 returns the built mask unchanged.
settlement_mask <- function(built_mask, min_settlement_ha, directions = 8,
                            name = "settlement") {
  built_area <- built_mask |>
    patch_ids(directions = directions) |>
    patch_area()
  threshold_settlement(built_area, built_mask, min_settlement_ha, name)
}

# Settlement mask from precomputed built patch areas, so that several
# minimum sizes can share one patch labelling (see settlement_masks()).
threshold_settlement <- function(built_area, built_mask, min_settlement_ha, name) {
  # Area is NA off built patches; those valid cells become 0 here, and NoData
  # is restored from the built mask.
  settlement <- terra::ifel(!is.na(built_area) & built_area >= min_settlement_ha, 1L, 0L) |>
    terra::mask(built_mask)
  names(settlement) <- name
  settlement
}

# Enclosure of each vegetation patch by settlement: the share of its
# perimeter, counted in cell sides, that borders a settlement cell.
#
# vegetation_ids  patch ids of one vegetation composite (from patch_ids()).
# settlement      settlement mask for one minimum size (settlement_mask()).
# barrier_mask    barrier mask (water, rock, sediment).
#
# Perimeter sides are the four sides of each vegetation cell (rook
# neighbours), so diagonal contact with settlement does not count even
# though patches are 8-connected. A rook neighbour of a vegetation cell is
# either vegetation of the same patch (not perimeter) or another cell:
#   - settlement cell:          numerator and denominator;
#   - other valid, non-barrier: denominator only (e.g. arable next to a
#                               veg_seminatural patch, or a built patch
#                               below the minimum settlement size);
#   - barrier or NoData:        left out of both (decided 2026-12-07), so
#                               vegetation between housing and a river
#                               reads as enclosed (interface islands);
#   - outside the raster:       treated as NoData, left out.
# ASSUMPTION: settlement and barrier cells are never vegetation. This holds
# for the LCM groupings in config.yml, where built, water and bare classes
# are in no vegetation composite. It would fail if built land were split to
# count some of it as vegetation (e.g. gardens as fuel, as proposed in
# UrbanFLARE): a vegetated garden cell that is also settlement would be in
# the patch and its border at once. The function stops if the layers
# overlap; see docs/wiki/RUI definition.md ("Vegetation enclosure").
#
# Returns the patch's enclosure share (0-1) on its cells; NA on all other
# cells and on patches with no counted perimeter side (bordered only by
# barrier and NoData).
vegetation_enclosure <- function(vegetation_ids, settlement, barrier_mask,
                                 name = "enclosure") {
  if (!terra::compareGeom(vegetation_ids, settlement, stopOnError = FALSE) ||
      !terra::compareGeom(vegetation_ids, barrier_mask, stopOnError = FALSE)) {
    stop("vegetation_ids, settlement and barrier_mask must share the same grid.")
  }
  is_vegetation <- !is.na(vegetation_ids)
  overlap <- is_vegetation & (settlement == 1 | barrier_mask == 1)
  if (isTRUE(terra::global(overlap, "max", na.rm = TRUE)[[1]] == 1)) {
    stop("Some vegetation cells are also settlement or barrier cells; ",
         "vegetation_enclosure() assumes these sets are disjoint.")
  }

  # 1/0 layers with no NA, so that focal sums count sides directly. NoData
  # is NA in the settlement mask and becomes 0 in both layers.
  is_settlement <- terra::ifel(is.na(settlement), 0L, settlement)
  is_barrier <- terra::ifel(is.na(barrier_mask), 0L, barrier_mask)
  is_counted <- terra::ifel(
    !is.na(settlement) & is_barrier == 0 & !is_vegetation, 1L, 0L
  )

  # Rook neighbours only; cells beyond the raster edge count as 0.
  rook <- matrix(c(0, 1, 0,
                   1, 0, 1,
                   0, 1, 0), nrow = 3, byrow = TRUE)
  count_sides <- function(layer) {
    terra::focal(layer, w = rook, fun = "sum", fillvalue = 0) |>
      terra::mask(vegetation_ids)
  }
  sides <- c(count_sides(is_settlement), count_sides(is_counted))

  # Sum side counts over each patch, then take the ratio. A ratio of 0/0
  # (no counted side) gives NaN, which terra stores as NA.
  patch_sides <- terra::zonal(sides, vegetation_ids, fun = "sum", as.raster = TRUE)
  enclosure <- patch_sides[[1]] / patch_sides[[2]]
  names(enclosure) <- name
  enclosure
}

# Label shares for each patch: the share of its cells in each class group.
#
# class_groups is a named list of class code vectors, e.g. the 8 vegetation
# class groups (decided 2026-12-07). Groups that do not occur in a patch get
# share 0, so a veg_improved_arable patch has 0 for every woodland group.
#
# Returns a tibble with one row per patch: patch_id, then one column per
# class group, named after it.
patch_class_shares <- function(patch_ids, class_raster, class_groups) {
  # One 1/0 layer per group; the mean of a 1/0 layer over a patch is the
  # share of the patch's cells in that group.
  group_masks <- class_masks(class_raster, class_groups)
  terra::zonal(group_masks, patch_ids, fun = "mean", na.rm = TRUE) |>
    tibble::as_tibble() |>
    dplyr::rename(patch_id = 1) |>
    dplyr::mutate(patch_id = as.integer(patch_id))
}

# ---- Pipeline helpers -------------------------------------------------------
# One layer per class set or threshold, like the helpers in R/neighbourhood.R.

# Patch ids for each layer of a multi-layer mask; layers keep their names.
# Ids are numbered separately in each layer.
patch_id_layers <- function(masks, directions = 8) {
  names(masks) |>
    purrr::map(\(set_name) {
      with_temp_cleanup(patch_ids(masks[[set_name]], directions, name = set_name))
    }) |>
    terra::rast()
}

# Patch area (ha) for each layer of a multi-layer patch id raster.
patch_areas <- function(id_layers) {
  names(id_layers) |>
    purrr::map(\(set_name) {
      with_temp_cleanup(patch_area(id_layers[[set_name]], name = set_name))
    }) |>
    terra::rast()
}

# Check that every value of x is in allowed (e.g. island settlement sizes
# within the sizes that have settlement masks); returns x unchanged.
check_subset <- function(x, allowed, what = "values") {
  missing <- setdiff(x, allowed)
  if (length(missing) > 0) {
    stop(what, " not in the allowed set: ", toString(missing))
  }
  x
}

# Layer name for one minimum settlement size, e.g. "settlement_5ha".
settlement_layer_name <- function(min_settlement_ha) {
  paste0("settlement_", min_settlement_ha, "ha")
}

# One settlement mask per minimum settlement size (sweep), named by
# settlement_layer_name().
# Built patches are labelled once and shared by every size.
settlement_masks <- function(built_mask, min_settlement_ha, directions = 8) {
  built_area <- built_mask |>
    patch_ids(directions = directions) |>
    patch_area()
  min_settlement_ha |>
    purrr::map(\(min_ha) {
      with_temp_cleanup(
        threshold_settlement(built_area, built_mask, min_ha, name = settlement_layer_name(min_ha))
      )
    }) |>
    terra::rast()
}

# Enclosure for every vegetation composite x settlement size: one layer per
# pair, named "<composite>__<settlement layer>", e.g.
# "veg_all__settlement_5ha" (double underscore because composite names
# contain single underscores).
#
# with_temp_cleanup() (R/terra_temp.R) runs gc() after each layer, freeing
# the previous layer's intermediates, and deletes its temp files. terra holds
# in-memory rasters in C++, so R does not see their size and rarely collects
# them on its own. Each vegetation_enclosure() call leaves ~9 GB of
# intermediates on London: on the laptop terra then falls back to disk, but on
# the local workstation (64 GB, so terra keeps everything in memory) six
# layers ran out of memory (2026-12-11). With gc() only each result (~0.5 GB) is kept.
vegetation_enclosures <- function(vegetation_ids, settlements, barrier_mask) {
  tidyr::expand_grid(composite = names(vegetation_ids), settlement = names(settlements)) |>
    purrr::pmap(\(composite, settlement) {
      with_temp_cleanup(vegetation_enclosure(
        vegetation_ids[[composite]], settlements[[settlement]], barrier_mask,
        name = paste(composite, settlement, sep = "__")
      ))
    }) |>
    terra::rast()
}

# Class-group shares for the patches of every vegetation composite, stacked
# into one tibble with a composite column. A patch is identified by
# composite and patch_id together, since ids restart in each layer.
patch_class_share_table <- function(vegetation_ids, class_raster, class_groups) {
  names(vegetation_ids) |>
    purrr::map(\(composite) {
      patch_class_shares(vegetation_ids[[composite]], class_raster, class_groups) |>
        dplyr::mutate(composite = composite, .before = 1)
    }) |>
    purrr::list_rbind()
}
