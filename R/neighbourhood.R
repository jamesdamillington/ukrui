# Neighbourhood stage: per-cell measures of what surrounds each cell of the
# LCM class raster (see GLOSSARY.md, "Neighbourhood measure"). These functions
# return SpatRasters and never write files.
#
# Conventions shared by every function here:
#   - Masks hold 1 (cell in the set), 0 (other valid cell) or NA (NoData).
#   - Distances are in CRS units (metres on British National Grid).
#   - In distance outputs, NA means NoData and nothing else; Inf means a valid
#     cell that no target can reach (including barrier cells themselves).
#     Inf keeps a test such as "distance <= d" FALSE instead of propagating
#     NA (NA | FALSE is NA in terra), so combined rules stay TRUE/FALSE on
#     every valid cell. Excluding water from a summary is then an explicit
#     step using the barrier mask, not a side effect of NA coding.

# Mask of cells whose class is in class_codes.
#
# terra::match() rather than %in%, which falls back to base R when terra is
# not attached. A non-match and NoData both come out as FALSE, so NoData is
# put back explicitly: otherwise NoData (e.g. beyond LCM coverage, or a tidal
# channel strip) would be indistinguishable from "valid but not in the set".
class_mask <- function(class_raster, class_codes, name = "mask") {
  if (terra::nlyr(class_raster) != 1) {
    stop("class_raster must be a single-layer SpatRaster of class codes.")
  }
  # Parentheses needed: |> binds more tightly than !.
  mask <- (!is.na(terra::match(class_raster, class_codes))) |>
    terra::as.int() |>
    terra::mask(class_raster)
  names(mask) <- name
  mask
}

# Distance from each valid cell to the nearest target cell, travelling around
# barrier cells (surface spread: fire on the ground cannot cross water, rock
# or bare sediment).
#
# target_mask and barrier_mask are masks as returned by class_mask() on the
# same grid. NoData cells are passable: NoData is not evidence of a barrier.
# A cell that is both target and barrier counts as target.
#
# Uses terra::gridDist, which finds the shortest path through neighbouring
# cells (8 directions). On open ground this overestimates straight-line
# distance by up to about 8% (e.g. 60.4 m instead of 55.9 m for a cell two
# across and one up at 25 m); the cost of routing around barriers.
# Known limitation: the surface test is therefore slightly stricter than its
# nominal d. Accepted and reported as a limitation (2026-12-01; see
# docs/wiki/RUI definition.md, "Neighbourhood stage").
#
# Returns distances on valid cells; NA on NoData; Inf on barrier cells
# (surface fire cannot enter them) and on valid cells cut off from every
# target (e.g. enclosed by water, rock or sediment).
surface_distance <- function(target_mask, barrier_mask, name = "surface_distance") {
  if (!terra::compareGeom(target_mask, barrier_mask, stopOnError = FALSE)) {
    stop("target_mask and barrier_mask must share the same grid.")
  }
  is_target <- terra::ifel(is.na(target_mask), 0, target_mask)
  is_barrier <- terra::ifel(is.na(barrier_mask), 0, barrier_mask)

  # Input coding for gridDist only (not the returned layer): 0 = target, any
  # other value = passable, NA = impassable, so barrier cells are set to NA
  # here. Built from scratch so that NoData cells (NA in the masks) become
  # passable. finish_distance() then recodes barrier cells to Inf and
  # restores NA for NoData, so in the output NA means NoData only.
  travel <- terra::ifel(is_target == 1, 0, terra::ifel(is_barrier == 1, NA, 1))

  # gridDist warns and returns NaN everywhere when there is no target.
  # Barrier cells come back NA, which finish_distance() turns into Inf.
  distance <- suppressWarnings(terra::gridDist(travel, target = 0))
  finish_distance(distance, valid = target_mask, name = name)
}

# Straight-line distance from each valid cell to the nearest target cell,
# ignoring barriers (spotting: embers cross water and other gaps).
#
# Returns distances on valid cells; NA on NoData; Inf everywhere valid if the
# mask has no target cells.
straight_distance <- function(target_mask, name = "straight_distance") {
  # terra::distance measures from NA cells to the nearest non-NA cell, so
  # every non-target cell (including NoData) is set to NA here.
  targets_only <- terra::ifel(target_mask == 1, 1, NA)
  distance <- terra::distance(targets_only)
  finish_distance(distance, valid = target_mask, name = name)
}

# Shared clean-up for distance layers: NA/NaN (barrier, unreachable, or no
# target at all) becomes Inf, then NoData cells become NA.
finish_distance <- function(distance, valid, name) {
  distance <- terra::ifel(is.na(distance), Inf, distance) |>
    terra::mask(valid)
  names(distance) <- name
  distance
}

# Circular focal window of the given radius (m), as a 1/0 weight matrix: 1 for
# cells whose centre lies within radius_m of the window's centre cell.
# terra::focalMat() returns weights that sum to 1; recoding them to 1/0 makes
# focal sums count cells.
focal_window <- function(raster, radius_m) {
  weights <- terra::focalMat(raster, radius_m, type = "circle")
  (weights > 0) * 1
}

# Number of valid (non-NoData) cells in each cell's window. Cells beyond the
# raster edge count as NoData (fillvalue = 0), consistent with NoData inside
# the raster. Not masked: the count is defined on NoData centre cells too.
focal_valid_count <- function(mask, window) {
  is_valid <- terra::as.int(!is.na(mask))
  terra::focal(is_valid, w = window, fun = "sum", fillvalue = 0)
}

# Share of a set (e.g. a vegetation composite) among the valid cells of a
# circular window around each cell.
#
# NoData is left out of the denominator, but water and other barrier cells
# stay in it (decided 2026-12-01; see docs/wiki/RUI definition.md): a window
# half over the sea at the clip edge is judged on its land, while a lake
# beside a town still dilutes that town's vegetation share. Cells beyond the
# raster edge are treated as NoData.
#
# valid_count is focal_valid_count(mask, window); pass it in so that several
# masks with the same NoData (all from one LCM raster) share one count.
#
# Returns the share (0-1) on valid cells, NA on NoData cells.
focal_share <- function(mask, window, valid_count = focal_valid_count(mask, window),
                        name = "focal_share") {
  in_set <- terra::ifel(is.na(mask), 0, mask)
  in_set_count <- terra::focal(in_set, w = window, fun = "sum", fillvalue = 0)
  # A valid centre cell is in its own window, so valid_count >= 1 there and
  # the division is safe on every cell that survives the mask.
  share <- (in_set_count / valid_count) |>
    terra::mask(mask)
  names(share) <- name
  share
}

# Fraction of each cell's window that is valid (not NoData, not beyond the
# raster edge), stored so zones with mostly-NoData windows can be flagged
# (decided 2026-12-01). NA on NoData cells, like the shares.
focal_valid_fraction <- function(mask, window, valid_count = focal_valid_count(mask, window),
                                 name = "focal_valid_fraction") {
  fraction <- (valid_count / sum(window)) |>
    terra::mask(mask)
  names(fraction) <- name
  fraction
}

# ---- Pipeline helpers -------------------------------------------------------

# Resolve the class sets named in the config's neighbourhood: section into
# LCM class codes.
#
# neighbourhood is run_config$neighbourhood; class_groups and composite_groups
# are named lists of class codes (composites already expanded). Names, not
# codes, are used in the config so that sets follow any regrouping.
#
# Returns a list:
#   built      - class codes of the built composite
#   barrier    - class codes of all barrier groups combined (water, rock, sediment)
#   vegetation - named list, one entry per vegetation composite
#   ember      - named list, one entry per ember-producing set
#   labels     - named list of the class groups that make up the vegetation
#                composites (the patch labels; 8 groups in provisional_v0).
#                Found by codes rather than group names: class groups
#                partition the classes and composites are unions of groups,
#                so a group lies wholly inside the vegetation or wholly out.
neighbourhood_class_sets <- function(neighbourhood, class_groups, composite_groups) {
  composite_names <- c(neighbourhood$built_composite, neighbourhood$vegetation_composites)
  unknown <- composite_names |> setdiff(names(composite_groups))
  if (length(unknown) > 0) {
    stop("Unknown composites in neighbourhood config: ", toString(unknown))
  }

  vegetation_codes <- composite_groups[neighbourhood$vegetation_composites] |> unlist()

  # expand_composite_groups() checks the group names and combines their codes.
  list(barrier = neighbourhood$barrier_groups) |>
    expand_composite_groups(class_groups) |>
    c(list(
      built = composite_groups[[neighbourhood$built_composite]],
      vegetation = composite_groups[neighbourhood$vegetation_composites],
      ember = neighbourhood$ember_sets |> expand_composite_groups(class_groups),
      labels = class_groups |> purrr::keep(\(codes) all(codes %in% vegetation_codes))
    ))
}

# One mask layer per class set, named after the set.
#
# class_sets is a named list of class code vectors, e.g. the $vegetation
# entry of neighbourhood_class_sets().
class_masks <- function(class_raster, class_sets) {
  class_sets |>
    purrr::imap(\(codes, set_name) {
      with_temp_cleanup(class_mask(class_raster, codes, name = set_name))
    }) |>
    unname() |>
    terra::rast()
}

# Per-layer loops below wrap each layer in with_temp_cleanup() (R/terra_temp.R),
# so temp space and memory peak at one layer, not all of them.

# Surface-spread distance to each layer of a multi-layer target mask, all
# around the same barrier. Output layers keep the target layer names.
surface_distances <- function(target_masks, barrier_mask) {
  names(target_masks) |>
    purrr::map(\(set_name) {
      with_temp_cleanup(surface_distance(target_masks[[set_name]], barrier_mask, name = set_name))
    }) |>
    terra::rast()
}

# Layer name for one radius, e.g. "r100m".
focal_radius_name <- function(radius_m) {
  paste0("r", radius_m, "m")
}

# Focal share of every mask layer at every radius: one layer per pair, named
# "<mask layer>__r<radius>m", e.g. "veg_all__r250m" (double underscore as in
# vegetation_enclosures()). The valid-cell count is computed once per radius
# and shared by all mask layers, which have the same NoData.
focal_shares <- function(masks, radii_m) {
  radii_m |>
    purrr::map(\(radius_m) {
      window <- focal_window(masks, radius_m)
      valid_count <- focal_valid_count(masks[[1]], window)
      names(masks) |>
        purrr::map(\(set_name) {
          with_temp_cleanup(focal_share(
            masks[[set_name]], window, valid_count,
            name = paste(set_name, focal_radius_name(radius_m), sep = "__")
          ))
        })
    }) |>
    purrr::list_flatten() |>
    terra::rast()
}

# Valid fraction of the window at every radius, one layer per radius named
# "r<radius>m". Computed from one mask layer; every mask from the same LCM
# raster has the same NoData.
focal_valid_fractions <- function(mask, radii_m) {
  radii_m |>
    purrr::map(\(radius_m) {
      window <- focal_window(mask, radius_m)
      with_temp_cleanup(focal_valid_fraction(mask, window, name = focal_radius_name(radius_m)))
    }) |>
    terra::rast()
}

# Straight-line distance to each layer of a multi-layer target mask. Output
# layers keep the target layer names.
straight_distances <- function(target_masks) {
  names(target_masks) |>
    purrr::map(\(set_name) {
      with_temp_cleanup(straight_distance(target_masks[[set_name]], name = set_name))
    }) |>
    terra::rast()
}
