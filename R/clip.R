# Study areas and clipping. These functions return objects and never write
# files (writing is in R/write.R).
#
# Design (decided 2026-12-13, see docs/wiki "RUI definition", "Study-area
# edge effects", and "Data"):
# - The study area is the union of a set of boundary polygons, e.g. London
#   plus its bordering fire and rescue service (FRS) areas, or all English
#   FRS areas for England.
# - Rasters are classified on the study area plus a 5 km buffer, so that
#   distances and patches near the edge of the core area are not truncated.
#   The buffer is a polygon buffer of the study area, and cells outside it
#   are masked (NoData), rather than cropping to a bounding box.
# - Zones (LSOAs) are selected for the core study area, not the buffer: only
#   core zones are summarised and reported.

# Dissolve boundary polygons into one study-area polygon.
#
# boundaries: sf polygons (e.g. FRS areas). Attributes are dropped.
# Returns an sf data frame with one row and a `name` column.
#
# st_make_valid() first, because boundary files can hold invalid rings that
# make st_union() fail or leave slivers.
study_area <- function(boundaries, name = "study_area") {
  geometry <- boundaries |>
    sf::st_make_valid() |>
    sf::st_union()

  sf::st_sf(name = name, geometry = geometry)
}

# Buffer a study area outwards by buffer_m metres.
#
# Assumes a projected CRS in metres (British National Grid). A geographic
# CRS would make buffer_m mean something else, so it is refused.
buffer_study_area <- function(area, buffer_m) {
  if (sf::st_is_longlat(area)) {
    stop("buffer_study_area() needs a projected CRS in metres, not longitude/latitude.")
  }
  if (buffer_m < 0) {
    stop("buffer_m must be zero or positive.")
  }

  sf::st_buffer(area, dist = buffer_m)
}

# Clip a raster to a polygon: crop to the polygon's extent, then set cells
# outside the polygon to NA.
#
# The crop snaps outwards to the raster's own cell grid, so the result is
# aligned with the source (a GB LCM clip shares the GB grid) and never
# resampled. A cell is kept if the polygon touches it (terra::mask()'s
# default, touches = TRUE), so the clip reaches up to one cell beyond the
# polygon edge, which is immaterial at the edge of a 5 km buffer.
#
# All bands are clipped; band names are kept. Masked cells are NA, which
# write_tiled_raster() stores as 0, the LCM NoData value.
#
# For large rasters terra works in chunks and may hold the result in a
# temporary file rather than memory; write it out with write_tiled_raster().
clip_raster <- function(raster, area) {
  if (!sf::st_crs(area) == sf::st_crs(terra::crs(raster))) {
    stop("Raster and area have different CRS; transform the area first.")
  }

  area_vect <- terra::vect(area)

  raster |>
    terra::crop(area_vect, snap = "out") |>
    terra::mask(area_vect)
}

# Select the zones that belong to a study area.
#
# A zone is selected if a point on its surface (sf::st_point_on_surface,
# which is always inside the polygon, unlike a centroid) lies inside the
# area. Each zone thus belongs to exactly one area, and zones whose edges
# differ slightly from the area's boundary (different generalisation or
# source, or coastline clipping) are neither lost nor picked up as slivers.
# Uncertain: a zone straddling the area's edge is assigned by one point; if
# edge zones matter, compare with an area-share rule.
#
# zones: sf polygons (e.g. LSOAs), in the same CRS as area.
# Returns the selected rows of zones, unchanged.
select_zones <- function(zones, area) {
  if (!sf::st_crs(zones) == sf::st_crs(area)) {
    stop("Zones and area have different CRS; transform one first.")
  }

  # point_on_surface warns that attributes are assumed constant; they are
  # only used for their row positions here.
  points <- suppressWarnings(sf::st_point_on_surface(sf::st_geometry(zones)))
  inside <- lengths(sf::st_intersects(points, sf::st_geometry(area))) > 0

  zones[inside, ]
}
