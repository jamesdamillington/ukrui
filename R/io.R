# Reading input data. These functions return objects and never write files.

# Read a UKCEH LCM 25m raster and name its bands.
# LCM 25m rasters have three bands:
#   1 = most likely land cover class
#   2 = per-parcel probability of that class (0-100)
#   3 = parcel purity (0-100)
# NoData is 0 in the source files, which terra reads as NA.
read_lcm <- function(path, band_names = c("class", "probability", "purity")) {
  lcm <- terra::rast(path)

  if (terra::nlyr(lcm) != length(band_names)) {
    stop("Expected ", length(band_names), " bands in ", path,
         " but found ", terra::nlyr(lcm), ".")
  }

  names(lcm) <- band_names
  lcm
}

# Read the settings for one run from the project config file.
#
# Returns a flat list: run_name, the run's own settings (lcm_year, lcm_path,
# lcm_scheme, study_area_path, study_area_buffer_m, zone_sets,
# primary_zone_set, class_grouping), the shared output paths (derived_dir,
# output_dir), class_groups and composite_groups from the run's named class
# grouping, and the shared neighbourhood settings as a list in
# $neighbourhood (NULL if the config has no neighbourhood: section), and
# the definition sweep settings in $sweep (NULL if there is no sweep:
# section).
# $zone_sets holds the run's zone sets by name, in the run's order, as
# resolve_zone_sets() gives them (the run's list of names is replaced).
# Class group and composite names in $neighbourhood are not checked here;
# that needs the class codes and happens where they are resolved.
# run = NULL uses the config's default_run.
read_run_config <- function(config_path = "config/config.yml", run = NULL) {
  config <- yaml::read_yaml(config_path)
  run <- run %||% config$default_run

  if (!run %in% names(config$runs)) {
    stop("Run '", run, "' not found in ", config_path,
         ". Available runs: ", toString(names(config$runs)), ".")
  }
  run_settings <- config$runs[[run]]

  grouping_name <- run_settings$class_grouping
  if (!grouping_name %in% names(config$class_groupings)) {
    stop("Class grouping '", grouping_name, "' not found in ", config_path, ".")
  }
  grouping <- config$class_groupings[[grouping_name]]

  run_settings$zone_sets <- resolve_zone_sets(
    config$zone_sets, unlist(run_settings$zone_sets), run_settings$primary_zone_set
  )

  list(run_name = run) |>
    c(run_settings) |>
    c(config$paths) |>
    c(grouping[c("class_groups", "composite_groups")]) |>
    c(list(neighbourhood = config$neighbourhood, sweep = config$sweep))
}

# A run's zone sets (2026-12-22): the named entries of the config's
# zone_sets section, as ukrui.config.resolve_zone_sets() in Python. id_name
# defaults to id_field for polygons and to "bng_ref" for BNG squares. Stops
# for an unknown or repeated name, a primary set not among names, or an
# unknown source. (Square sizes and required keys are checked in Python,
# which makes the zones.)
resolve_zone_sets <- function(zone_sets, names, primary) {
  unknown <- setdiff(names, names(zone_sets))
  if (length(unknown) > 0) {
    stop("Unknown zone sets: ", toString(unknown), ". Defined: ", toString(names(zone_sets)), ".")
  }
  if (anyDuplicated(names) > 0) stop("Zone sets listed twice: ", toString(names), ".")
  if (!primary %in% names) {
    stop("primary_zone_set '", primary, "' is not among the run's zone_sets (", toString(names), ").")
  }
  defaults <- list(polygons = \(s) s$id_field, bng_squares = \(s) "bng_ref")
  zone_sets[names] |>
    purrr::imap(\(settings, name) {
      if (!settings$source %in% names(defaults)) {
        stop("Zone set ", name, ": unknown source '", settings$source, "'.")
      }
      settings$id_name <- settings$id_name %||% defaults[[settings$source]](settings)
      settings
    })
}

