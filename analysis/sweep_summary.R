# Summarise sweep v1 (R/sweep.R; 252 definitions per composite) into small
# tables to read on the laptop. Run from the project root after
# targets::tar_make(), on the machine holding the store (England: glandon):
#   TAR_PROJECT=england RUI_RUN=england_rui_2022 Rscript analysis/sweep_summary.R
#
# Writes to outputs/<run>/sweep_summary/:
#   totals.csv         area per definition, kind and type over the whole
#                      study area (primary zone set), with the definition's
#                      parameter values and the area as a share of the
#                      study area's land.
#   effects.csv        per parameter value, the area across definitions:
#                      mean, min and max over all combinations of the other
#                      parameters (main effect), and the area with the other
#                      parameters at their defaults (one at a time).
#   zone_set_check.csv largest difference in totals between zone sets. All
#                      zone sets cover the same land, so this should be
#                      small: a check, not a result. Not exactly 0 (London
#                      SE: up to ~1 ha of vegetation), presumably because
#                      the LSOA coastline and the study-area clip of the
#                      squares differ slightly at the edges (unconfirmed).
#   zone_spread.csv    per zone set, composite, kind and type: zones where
#                      any definition gives the type area (count, share of
#                      all zones), agreement between definitions in those
#                      zones (strict: share of zones where all do; average:
#                      mean share of definitions that do) and how far the
#                      definitions' areas differ within zones. Per-definition
#                      zone areas are not stored (only mean, sd, min, max and
#                      share_with_area per zone), so this measures spread
#                      within zones, not whether zone rankings hold.

library(targets)
source("R/rui_types.R")

run_config <- tar_read(run_config)
primary_set <- run_config$primary_zone_set
parameters <- tar_read(sweep_parameters)
definitions <- tar_read(sweep_definition_table) |>
  dplyr::select("composite", "definition", dplyr::all_of(parameters))
totals <- tar_read(sweep_totals)
composition <- tar_read(zone_composition_sets) |>
  dplyr::select("zone_set", "zone_id", "valid_area_m2")

out_dir <- file.path(run_config$output_dir, run_config$run_name, "sweep_summary")
dir.create(out_dir, showWarnings = FALSE, recursive = TRUE)

# ---- Totals per definition (primary zone set) --------------------------------
land_ha <- composition |>
  dplyr::filter(.data$zone_set == primary_set) |>
  dplyr::summarise(land_ha = sum(.data$valid_area_m2) / 10000) |>
  dplyr::pull("land_ha")

primary_totals <- totals |>
  dplyr::filter(.data$zone_set == primary_set) |>
  dplyr::select(-"zone_set") |>
  dplyr::left_join(definitions, by = c("composite", "definition")) |>
  dplyr::mutate(share_of_land = .data$area_ha / land_ha)
readr::write_csv(primary_totals, file.path(out_dir, "totals.csv"))

# ---- Parameter effects -------------------------------------------------------
# Default value of each swept parameter (same for every composite in v1, but
# looked up per composite in case that changes).
defaults <- unique(definitions$composite) |>
  purrr::map(\(composite) {
    default <- default_definition(run_config$neighbourhood, composite)
    tibble::tibble(composite = composite, parameter = parameters,
                   default = unlist(default[parameters]))
  }) |>
  purrr::list_rbind()

# One row per definition, kind, type and swept parameter, with that
# parameter's value and whether every other swept parameter is at default.
long <- primary_totals |>
  tidyr::pivot_longer(dplyr::all_of(parameters), names_to = "parameter", values_to = "value") |>
  dplyr::left_join(defaults, by = c("composite", "parameter")) |>
  dplyr::mutate(at_default = .data$value == .data$default)
others_at_default <- long |>
  dplyr::group_by(.data$composite, .data$definition, .data$kind, .data$type) |>
  dplyr::mutate(n_off_default = sum(!.data$at_default)) |>
  dplyr::ungroup()

effects <- others_at_default |>
  dplyr::group_by(.data$composite, .data$kind, .data$type, .data$parameter, .data$value, .data$default) |>
  dplyr::summarise(
    mean_ha = mean(.data$area_ha),
    min_ha = min(.data$area_ha),
    max_ha = max(.data$area_ha),
    # Only this parameter off default (or none, at its default value).
    one_at_a_time_ha = .data$area_ha[.data$n_off_default == as.integer(!.data$at_default)][1],
    .groups = "drop"
  )
readr::write_csv(effects, file.path(out_dir, "effects.csv"))

# ---- Zone sets: totals should agree ------------------------------------------
zone_set_check <- totals |>
  dplyr::group_by(.data$composite, .data$definition, .data$kind, .data$type) |>
  dplyr::summarise(spread_ha = max(.data$area_ha) - min(.data$area_ha), .groups = "drop") |>
  dplyr::group_by(.data$composite, .data$kind, .data$type) |>
  dplyr::summarise(max_spread_ha = max(.data$spread_ha), .groups = "drop")
readr::write_csv(zone_set_check, file.path(out_dir, "zone_set_check.csv"))

# ---- Spread within zones -----------------------------------------------------
# Read last: sweep_zones is the large target (3.7M rows on England).
zones <- tar_read(sweep_zones) |>
  dplyr::left_join(composition, by = c("zone_set", "zone_id")) |>
  dplyr::mutate(
    land_ha = .data$valid_area_m2 / 10000,
    # Range across definitions as a share of the zone's land.
    range_share = (.data$max_ha - .data$min_ha) / .data$land_ha
  )

n_zones <- dplyr::count(composition, .data$zone_set, name = "n_zones_total")

zone_spread <- zones |>
  dplyr::group_by(.data$zone_set, .data$composite, .data$kind, .data$type) |>
  dplyr::summarise(
    n_zones_any = dplyr::n(), # zones where some definition gives the type area
    # Strict agreement: share of those zones where every definition does.
    share_zones_all = mean(.data$share_with_area == 1),
    # Average agreement: share of definitions giving the type area, averaged
    # over those zones (the per-zone value is share_with_area, mapped by
    # analysis/map_sweep_agreement.R).
    mean_agreement = mean(.data$share_with_area),
    median_cv = stats::median(.data$sd_ha / .data$mean_ha),
    median_range_share = stats::median(.data$range_share),
    p90_range_share = stats::quantile(.data$range_share, 0.9, names = FALSE),
    .groups = "drop"
  ) |>
  dplyr::left_join(n_zones, by = "zone_set") |>
  dplyr::mutate(share_zones_any = .data$n_zones_any / .data$n_zones_total, .after = "n_zones_any")
readr::write_csv(zone_spread, file.path(out_dir, "zone_spread.csv"))

message("Wrote ", out_dir)
