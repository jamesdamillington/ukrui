# Map average agreement between the definitions of sweep v1 per zone: the
# share of definitions giving an RUI type any area in the zone
# (share_with_area of target sweep_zones), where at least one definition
# does. Zones where no definition gives the type area are shown and stored
# as NA ("never allocated"). Shows where definitions disagree, to zoom in on
# with the cell-level maps (exploration/rui_types__*.tif) in QGIS.
#
# Run from the project root on the machine holding the targets store
# (England: glandon), after targets::tar_make():
#   TAR_PROJECT=england RUI_RUN=england_rui_2022 Rscript analysis/map_sweep_agreement.R
#
# Writes:
#   <derived_dir>/<run>/exploration/sweep_agreement__<zone set>.fgb
#       zones of each set (LSOAs clipped to the coast; whole squares), one
#       column per composite, kind and type: agree__<composite>__<kind>__<type>
#       (0-1; NA = never allocated). FlatGeobuf, as Windows QGIS cannot
#       open GeoPackages in WSL.
#   <output_dir>/<run>/sweep_summary/figures/agreement/
#       <zone set>__<composite>__<kind>.png, one panel per RUI type.
#
# Memory: sweep_zones (3.7M rows on England) and the largest zone layer
# (529,000 500 m squares; LSOAs at full resolution, 0.5 GB on disk) are
# held at once, a few GB; one zone set at a time.

library(targets)
library(ggplot2)
library(patchwork)

run_config <- tar_read(run_config)
zone_set_grid <- tar_read(zone_set_grid)
run_derived <- file.path(run_config$derived_dir, run_config$run_name)
exploration_dir <- file.path(run_derived, "exploration")
figure_dir <- file.path(run_config$output_dir, run_config$run_name, "sweep_summary", "figures", "agreement")
dir.create(figure_dir, showWarnings = FALSE, recursive = TRUE)

type_labels <- c(island = "Island", isolated = "Isolated", intermix = "Intermix", classic = "Classic")
# RUI type colours (as analysis/figure_sweep.R and qgis/rui_types.qml). Each
# type's map runs from a pale tint of its colour (few definitions allocate
# the type) to the type's own colour (every definition does), so full
# agreement shows in the colour used for the type everywhere else.
type_colours <- c(island = "#6a4ce2", isolated = "#00b894", intermix = "#f2a600", classic = "#ec4647")
mix <- function(colour, with, share) {
  grDevices::colorRampPalette(c(colour, with))(101)[round(share * 100) + 1]
}
type_ramp <- function(type) c(mix(type_colours[[type]], "white", 0.85), type_colours[[type]])
never_colour <- "#d9d9d9" # zones where no definition allocates the type
composite_labels <- c(
  veg_seminatural = "Semi-natural", veg_no_arable = "+ improved grassland", veg_all = "+ arable"
)

# not_rui is a diagnostic only (CLAUDE.md, 2026-12-18).
agreement <- tar_read(sweep_zones) |>
  dplyr::filter(.data$type != "not_rui") |>
  dplyr::select("zone_set", "zone_id", "composite", "kind", "type", agreement = "share_with_area")

for (i in seq_len(nrow(zone_set_grid))) {
  zone_set <- zone_set_grid$zone_set[[i]]
  id_name <- zone_set_grid$id_name[[i]]
  set_config <- run_config$zone_sets[[zone_set]]
  is_squares <- identical(set_config$source, "bng_squares")
  message("Zone set ", zone_set)

  # Whole squares (as on the BNG); LSOAs as clipped to the coast.
  zones <- sf::st_read(file.path(run_derived, "zones", paste0(zone_set, ".gpkg")),
                       layer = if (is_squares) "squares" else "zones", quiet = TRUE) |>
    dplyr::select(dplyr::all_of(id_name))
  set_agreement <- agreement |>
    dplyr::filter(.data$zone_set == .env$zone_set) |>
    dplyr::select(-"zone_set")

  # ---- FlatGeobuf for QGIS: one column per composite, kind and type ----------
  wide <- set_agreement |>
    tidyr::pivot_wider(
      names_from = c("composite", "kind", "type"), names_glue = "agree__{composite}__{kind}__{type}",
      values_from = "agreement"
    ) |>
    dplyr::rename(!!id_name := "zone_id")
  layer <- dplyr::left_join(zones, wide, by = id_name)
  fgb <- file.path(exploration_dir, sprintf("sweep_agreement__%s.fgb", zone_set))
  sf::st_write(layer, fgb, driver = "FlatGeobuf", delete_dsn = TRUE, quiet = TRUE)
  message("  wrote ", fgb)
  rm(layer, wide)

  # ---- PNG maps ----------------------------------------------------------------
  # Squares drawn as tiles at their centres (fast for 529,000 squares);
  # LSOAs as polygons, simplified to 50 m for drawing only.
  if (is_squares) {
    centres <- sf::st_coordinates(sf::st_centroid(sf::st_geometry(zones)))
    base <- tibble::tibble(zone_id = zones[[id_name]], x = centres[, 1], y = centres[, 2])
  } else {
    base <- zones |>
      sf::st_simplify(dTolerance = 50, preserveTopology = TRUE) |>
      dplyr::rename(zone_id = dplyr::all_of(id_name))
  }
  rm(zones)

  for (composite in names(composite_labels)) {
    for (kind in c("settlement", "vegetation")) {
      values <- set_agreement |>
        dplyr::filter(.data$composite == .env$composite, .data$kind == .env$kind) |>
        dplyr::select("zone_id", "type", "agreement")
      # One map per RUI type (every zone; NA where never allocated), each with its own colour ramp and legend.
      maps <- purrr::map(names(type_labels), \(type) {
        values_type <- values |>
          dplyr::filter(.data$type == .env$type) |>
          dplyr::select("zone_id", "agreement")
        data <- dplyr::left_join(base, values_type, by = "zone_id")
        if (is_squares) {
          map_layer <- geom_tile(aes(x = .data$x, y = .data$y, fill = .data$agreement), data = data,
                                 width = set_config$size_m, height = set_config$size_m)
        } else {
          map_layer <- geom_sf(aes(fill = .data$agreement), data = data, colour = NA)
        }
        ggplot() +
          map_layer +
          coord_sf(crs = sf::st_crs(27700), datum = NA) +
          scale_fill_gradientn(colours = type_ramp(type), limits = c(0, 1), labels = scales::percent,
                               na.value = never_colour, name = NULL) +
          labs(title = type_labels[[type]], x = NULL, y = NULL) +
          theme_void(base_size = 10) +
          theme(plot.title = element_text(face = "bold"), legend.position = "right",
                legend.key.height = grid::unit(1.2, "cm"))
      })
      plot <- patchwork::wrap_plots(maps, nrow = 1) +
        plot_annotation(
          title = sprintf("Average agreement between definitions: %s, %s, %s",
                          zone_set, composite_labels[[composite]], kind),
          subtitle = "Share of definitions allocating the RUI type in the zone. Grey: no definition allocates it."
        )
      png <- file.path(figure_dir, sprintf("%s__%s__%s.png", zone_set, composite, kind))
      ggsave(png, plot, width = 14, height = 5, dpi = 200, bg = "white")
      message("  wrote ", png)
    }
  }
}
