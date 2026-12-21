# Check rui_type_area() (R/rui_types.R, from the level table) against the
# four-type maps of analysis/map_rui_types.py, per zone, for the default
# definition (d 100 m, L 50 ha, S 50 ha, default island, isolated and
# intermix rules). The maps classify every cell directly in Python; the
# level table codes cells by test level and R applies type order, so the
# two should agree up to known differences:
#   - vegetation ties: the maps settle a vegetation cell equidistant from
#     two settlement cells of different types by type order, the level
#     table by the nearest_settlement layer (0.14% of London SE vegetation,
#     accepted 2026-12-21);
#   - the maps must be current (rerun map_rui_types.py after layer changes).
#
# Run from the project root after targets::tar_make():
#   Rscript analysis/compare_level_types.R
# Writes outputs/<run>/compare_level_types.csv (per composite, kind and
# type: area from each method and the largest zone difference).

library(targets)
source("R/io.R")

run_config <- tar_read(run_config)
id_field <- tar_read(zone_id_field)
types <- tar_read(rui_types_default)
zones <- tar_read(zones)
nb <- run_config$neighbourhood
exploration <- file.path(run_config$derived_dir, run_config$run_name, "exploration")
type_names <- c("island", "isolated", "intermix", "classic", "not_rui")

# Area per zone of each code of one map: settlement codes 1-5, vegetation
# 11-15 (map_rui_types.py), with exactextract coverage as in the level table.
map_area <- function(composite) {
  path <- file.path(exploration, sprintf("rui_types__%s__d%gm__classic%gha.tif", composite,
                                         nb$default_reach_distance_m, nb$default_classic_min_settlement_ha))
  raster <- terra::rast(path)
  cell_ha <- prod(terra::res(raster)) / 10000
  fractions <- exactextractr::exact_extract(raster, zones, c("count", "frac"), append_cols = id_field,
                                            progress = FALSE)
  fractions |>
    tidyr::pivot_longer(dplyr::starts_with("frac_"), names_to = "code", names_prefix = "frac_",
                        values_to = "frac") |>
    dplyr::mutate(code = as.integer(code)) |>
    dplyr::filter(code > 0, frac > 0) |>
    dplyr::transmute(
      composite = composite,
      .data[[id_field]],
      kind = dplyr::if_else(code > 10, "vegetation", "settlement"),
      type = type_names[code %% 10],
      map_ha = frac * count * cell_ha
    )
}

maps <- unlist(nb$vegetation_composites) |>
  purrr::map(map_area) |>
  purrr::list_rbind()

joined <- dplyr::full_join(
  types |> dplyr::rename(table_ha = area_ha),
  maps,
  by = c("composite", id_field, "kind", "type")
) |>
  dplyr::mutate(dplyr::across(c(table_ha, map_ha), \(x) dplyr::coalesce(x, 0)))

summary <- joined |>
  # Zone differences first: summarise() would otherwise use the totals.
  dplyr::mutate(zone_diff = abs(table_ha - map_ha)) |>
  dplyr::summarise(
    max_zone_diff_ha = max(zone_diff),
    zones_differing = sum(zone_diff > 0.01),
    table_ha = sum(table_ha),
    map_ha = sum(map_ha),
    .by = c(composite, kind, type)
  ) |>
  dplyr::mutate(diff_pct = 100 * (table_ha - map_ha) / map_ha) |>
  dplyr::arrange(composite, kind, match(type, type_names))

print(summary, n = Inf, width = Inf)
output <- file.path(run_config$output_dir, run_config$run_name, "compare_level_types.csv")
readr::write_csv(summary, output)
message("Wrote ", output)
