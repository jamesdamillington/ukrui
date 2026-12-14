# Visual checks of the candidate vegetation composites against known fire sites.
#
# Questions this script is meant to help answer (see CLAUDE.md open questions):
#   - What LCM class is the ground at known London grass fires? If it is mostly
#     Improved grassland (4), veg_seminatural cannot see these fires at all.
#   - Does the LSOA containing each site stand out on any composite?
#   - Why do a few zones have valid_area_share < 0.99 (clipped raster extent,
#     or NoData within the raster, e.g. estuary)?
#
# This is an eyeball check on a handful of sites, not validation: an LSOA can
# score high without the definition explaining the fire, and a large LSOA can
# dilute a small burn.
#
# Run after targets::tar_make(), from the project root:
#   source("analysis/map_composites.R")
# Figures are written to outputs/<run>/figures/ at the end of the script.

library(dplyr)
library(tidyr)
library(ggplot2)
library(sf)

targets::tar_source("R") # read_lcm(), lcm_class_table(), class_fraction_name()

composition <- targets::tar_read(zone_composition)
zones <- targets::tar_read(zones)
run_config <- targets::tar_read(run_config)
lcm_file <- targets::tar_read(lcm_file)
id_field <- targets::tar_read(zone_id_field) # output name (LSOA21CD), not the source field

lcm_class <- read_lcm(lcm_file)[["class"]]

# Analysis settings for this script only (not pipeline parameters).
composite_cols <- c(
  "cmp_built", "cmp_veg_seminatural", "cmp_veg_improved_arable", "cmp_veg_all"
)
window_half_width_m <- 2000 # close-up maps: 4 km x 4 km around each site
# No burned-area perimeters available, so a fixed circle stands in for the
# burned ground. 250 m radius ~ 20 ha; arbitrary, and larger than some burns.
site_buffer_m <- 250

# Approximate UKCEH LCM colour scheme, so maps look familiar.
class_table <- lcm_class_table(run_config$lcm_scheme) |>
  mutate(colour = c(
    "#FF0000", "#006600", "#732600", "#00FF00", "#7FE57F", "#70A800",
    "#998100", "#FFFF00", "#801A80", "#E68CA6", "#008073", "#D2D2FF",
    "#000080", "#0000FF", "#CCB300", "#CCB300", "#FFFF80", "#FFFF80",
    "#8080FF", "#000000", "#808080"
  ))
class_colours <- setNames(class_table$colour, class_table$class_name)

# ---- Reference sites ---------------------------------------------------------
# Read straight from the config file: sites are shared across runs, so they
# are not part of read_run_config()'s per-run list.
sites <- targets::tar_read(config_file) |>
  yaml::read_yaml() |>
  purrr::pluck("reference_sites") |>
  bind_rows(.id = "site_id") |>
  st_as_sf(coords = c("lon", "lat"), crs = 4326) |>
  st_transform(st_crs(zones))

# Flag sites outside the study area rather than failing on them later.
sites <- sites |>
  st_join(zones, join = st_within) |>
  rename(zone_id = all_of(id_field))
if (anyNA(sites$zone_id)) {
  warning("Sites outside the study zones: ",
          toString(sites$label[is.na(sites$zone_id)]))
}

# ---- 1. Composite maps across the study area ---------------------------------
zone_composites <- zones |>
  left_join(select(composition, all_of(c(id_field, composite_cols))), by = id_field)

composite_map <- zone_composites |>
  pivot_longer(all_of(composite_cols), names_to = "composite", values_to = "fraction") |>
  mutate(composite = factor(composite, levels = composite_cols)) |>
  ggplot() +
  geom_sf(aes(fill = fraction), colour = NA) +
  geom_sf(data = sites, shape = 21, fill = "red", colour = "white", size = 2) +
  scale_fill_viridis_c(limits = c(0, 1), name = "Share of\nvalid area") +
  facet_wrap(~composite) +
  theme_void()

# ---- 2. What is on the ground at each site? ----------------------------------
# Class at the site point, and class shares within the buffer around it.
site_point_class <- terra::extract(lcm_class, terra::vect(sites))$class

site_buffer_shares <- sites |>
  st_buffer(site_buffer_m) |>
  exactextractr::exact_extract(lcm_class, y = _, fun = "frac",
                               append_cols = "label", progress = FALSE) |>
  pivot_longer(-label, names_to = "class_code", values_to = "share",
               names_prefix = "frac_", names_transform = as.integer) |>
  left_join(class_table, by = "class_code") |>
  filter(share > 0) |>
  arrange(label, desc(share)) |>
  select(label, class_code, class_name, share)

site_point_classes <- sites |>
  st_drop_geometry() |>
  mutate(class_code = site_point_class) |>
  left_join(class_table, by = "class_code") |>
  select(site_id, label, zone_id, class_code, class_name)

cat("LCM class at each site point:\n")
print(site_point_classes)

cat("\nClass shares within", site_buffer_m, "m of each site:\n")
print(site_buffer_shares, n = Inf)

# Where does each site's LSOA sit in the study-area distribution of each
# composite? Percentile near 1 = among the highest-scoring zones.
site_zone_percentiles <- composition |>
  select(all_of(c(id_field, composite_cols))) |>
  mutate(across(all_of(composite_cols), percent_rank, .names = "{.col}_pctl")) |>
  inner_join(st_drop_geometry(select(sites, site_id, label, zone_id)),
             by = setNames("zone_id", id_field)) |>
  relocate(site_id, label)

cat("\nSite LSOA values and percentiles across all zones:\n")
print(site_zone_percentiles, width = Inf)

# ---- Close-up maps: LCM classes with LSOA boundaries -------------------------
# Raster to data frame for geom_raster(); fine at 4 km x 4 km (~25k pixels).
lcm_window_df <- function(window) {
  lcm_class |>
    terra::crop(terra::vect(window)) |>
    terra::as.data.frame(xy = TRUE, na.rm = FALSE) |>
    left_join(class_table, by = c("class" = "class_code"))
}

site_closeup <- function(site) {
  window <- site |>
    st_buffer(window_half_width_m, endCapStyle = "SQUARE")
  ggplot() +
    geom_raster(data = lcm_window_df(window), aes(x, y, fill = class_name)) +
    geom_sf(data = st_crop(zones, window), fill = NA, colour = "white",
            linewidth = 0.4) +
    geom_sf(data = st_buffer(site, site_buffer_m), fill = NA, colour = "magenta",
            linewidth = 0.8) +
    scale_fill_manual(values = class_colours, na.value = "grey90",
                      name = "LCM class") +
    coord_sf(datum = NULL, expand = FALSE) +
    labs(title = site$label,
         subtitle = paste0("LSOA ", site$zone_id, "; circle = ",
                           site_buffer_m, " m buffer")) +
    theme_void()
}

site_maps <- split(sites, sites$site_id) |> purrr::map(site_closeup)

# ---- 3. Zones with incomplete LCM coverage -----------------------------------
# Splits the missing area into (a) outside the raster extent - study area
# clipped too tight - and (b) inside the extent but NoData, e.g. open water
# or intertidal ground. Inspect the map too: if the raster was masked to a
# polygon, a too-tight clip will show as NoData (b) along the mask edge.
raster_extent <- terra::ext(lcm_class) |>
  terra::vect(crs = terra::crs(lcm_class)) |>
  st_as_sf()

incomplete_zones <- composition |>
  filter(valid_area_share < 0.99) |>
  select(all_of(id_field), zone_area_m2, valid_area_m2, valid_area_share)

incomplete_geom <- zones |>
  filter(.data[[id_field]] %in% incomplete_zones[[id_field]])

# st_difference() returns only zones with some area outside the extent (zero
# rows if none), so build the table from its own result, not incomplete_geom.
outside_extent <- st_difference(incomplete_geom, raster_extent)
outside_extent <- tibble(
  !!id_field := outside_extent[[id_field]],
  outside_extent_m2 = as.numeric(st_area(outside_extent))
)

incomplete_missing_area <- incomplete_zones |>
  left_join(outside_extent, by = id_field) |>
  # st_difference drops zones wholly inside the extent; they have none outside.
  mutate(
    outside_extent_m2 = coalesce(outside_extent_m2, 0),
    nodata_inside_m2 = zone_area_m2 - valid_area_m2 - outside_extent_m2
  )

cat("\nZones with valid_area_share < 0.99: where is the missing area?\n")
print(incomplete_missing_area, width = Inf)

incomplete_map <- function(zone) {
  window <- zone |> st_buffer(250)
  ggplot() +
    geom_raster(data = lcm_window_df(window), aes(x, y, fill = class_name)) +
    geom_sf(data = zone, fill = NA, colour = "magenta", linewidth = 0.8) +
    scale_fill_manual(values = class_colours, na.value = "white",
                      name = "LCM class (white = NoData)") +
    coord_sf(datum = NULL, expand = FALSE) +
    labs(title = zone[[id_field]]) +
    theme_void()
}

incomplete_maps <- split(incomplete_geom, incomplete_geom[[id_field]]) |>
  purrr::map(incomplete_map)

# ---- Save tables and figures -------------------------------------------------
run_dir <- file.path(run_config$output_dir, run_config$run_name)

site_point_classes |>
  write_zone_table(file.path(run_dir, "check_site_point_class.csv"))
site_buffer_shares |>
  mutate(buffer_m = site_buffer_m) |>
  write_zone_table(file.path(run_dir, "check_site_buffer_shares.csv"))
site_zone_percentiles |>
  write_zone_table(file.path(run_dir, "check_site_zone_percentiles.csv"))
incomplete_missing_area |>
  write_zone_table(file.path(run_dir, "check_incomplete_zones.csv"))
cat("\nTables written to", run_dir, "\n")

fig_dir <- file.path(run_dir, "figures")
dir.create(fig_dir, recursive = TRUE, showWarnings = FALSE)

ggsave(file.path(fig_dir, "composites_study_area.png"), composite_map,
       width = 10, height = 9, dpi = 200, bg = "white")
purrr::iwalk(site_maps, \(p, id) ggsave(
  file.path(fig_dir, paste0("site_", id, ".png")), p,
  width = 8, height = 6.5, dpi = 200, bg = "white"
))
purrr::iwalk(incomplete_maps, \(p, id) ggsave(
  file.path(fig_dir, paste0("incomplete_", id, ".png")), p,
  width = 8, height = 6.5, dpi = 200, bg = "white"
))
cat("\nFigures written to", fig_dir, "\n")
