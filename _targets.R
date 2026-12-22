# Analysis of the raster pipeline's outputs.
#
# The rasters, zones and zone composition are made by the Python pipeline
# (Snakefile; decided 2026-12-14), so build them first, then the R targets.
# From the project root, in the ukrui conda environment, then in R:
#   snakemake --cores 4 --resources mem_mb=12000      # laptop; see Snakefile
#   targets::tar_make()               # only out-of-date steps rerun
#   targets::tar_read(zone_composition)
#
# To use a run other than the config's default_run (both tools):
#   snakemake ... --config run=run_name
#   Sys.setenv(RUI_RUN = "run_name"); targets::tar_make()
#
# Targets here read the Python outputs as file targets: when Snakemake
# rewrites a file with new content, the targets that read it rerun. A file
# that does not exist yet stops tar_make() with its path: run snakemake.
# Neighbourhood rasters are VRTs stacking single-band files (R's file and
# band names); terra::rast() reads them like multi-band GeoTIFFs. Each VRT
# is rewritten whenever one of its layers changes, so tracking the VRT is
# enough.
#
# Current stage: nothing downstream yet. The classification sweep,
# validation and exposure analysis will be built on these targets.

library(targets)

tar_option_set(
  packages = c("sf", "readr", "dplyr", "purrr", "tidyr", "tibble")
)

tar_source("R")

# Which run to read. targets tracks this global, so changing it invalidates
# downstream targets. All runs share one _targets/ store for now.
selected_run <- Sys.getenv("RUI_RUN", unset = "") |>
  (\(x) if (x == "") NULL else x)()

# Neighbourhood files written by the Python pipeline (Snakefile STACKS), in
# <derived_dir>/<run>/neighbourhood/.
neighbourhood_stacks <- c(
  "masks_base", "masks_vegetation", "masks_ember",
  "surface_distance_vegetation", "surface_distance_settlement", "straight_distance_ember",
  "settlement_masks", "patch_ids_vegetation", "patch_area_vegetation",
  "enclosure_vegetation", "focal_share", "focal_valid_fraction",
  "edge_sides", "edge_largest_patch"
)
# masks_focal_extra (masks used only for focal share, config
# focal_extra_masks) is not tracked: it exists only if that list is set, and
# its focal shares are in focal_share.

list(
  # ---- Configuration ---------------------------------------------------------
  tar_target(config_file, "config/config.yml", format = "file"),
  tar_target(run_config, read_run_config(config_file, run = selected_run)),
  # The primary zone set (config primary_zone_set; 2026-12-22): the zone set
  # these targets read, and its identifier's name in every output (e.g.
  # LSOA21CD). Mapping over all of a run's zone sets is still to come.
  tar_target(primary_zone_set, run_config$primary_zone_set),
  tar_target(zone_id_field, run_config$zone_sets[[primary_zone_set]]$id_name),
  tar_target(class_codes, lcm_class_table(run_config$lcm_scheme)$class_code),
  tar_target(
    class_groups,
    run_config$class_groups |> validate_class_groups(class_codes)
  ),
  tar_target(
    composite_groups,
    run_config$composite_groups |> expand_composite_groups(class_groups)
  ),

  # Output folders as their own targets. A target that used run_config
  # directly would rerun whenever any setting in it changed; these strings
  # change only if the folders or run_name do.
  tar_target(run_derived_dir, file.path(run_config$derived_dir, run_config$run_name)),
  tar_target(neighbourhood_dir, file.path(run_derived_dir, "neighbourhood")),
  tar_target(run_output_dir, file.path(run_config$output_dir, run_config$run_name)),
  # Zone tables of the primary zone set: <output_dir>/<run>/zones/<set>/.
  tar_target(zone_dir, file.path(run_output_dir, "zones", primary_zone_set)),

  # ---- Python pipeline outputs -----------------------------------------------
  # The LCM clipped to the study area plus buffer (bands class, probability,
  # purity; NoData 0).
  tar_target(lcm_file, file.path(run_derived_dir, "lcm_tiled.tif"), format = "file"),
  # Zones of the primary zone set in the core study area (LSOAs: point on
  # surface inside it).
  tar_target(
    zones_file,
    file.path(run_derived_dir, "zones", paste0(primary_zone_set, ".gpkg")),
    format = "file"
  ),
  tar_target(zones, sf::st_read(zones_file, layer = "zones", quiet = TRUE)),
  # Composition of each zone of every zone set: class fractions, areas
  # (zone_area_m2, valid_area_m2, valid_area_share: the share with LCM data,
  # low for coastal squares), group (grp_) and composite (cmp_) sums, mean
  # probability and purity. One branch per zone set, stacked with zone_set
  # and zone_id (R/zone_sets.R); zone_composition is the primary set's, under
  # its own id column.
  tar_target(
    zone_set_grid,
    tibble::tibble(
      zone_set = names(run_config$zone_sets),
      id_name = unname(purrr::map_chr(run_config$zone_sets, "id_name"))
    )
  ),
  tar_target(
    zone_composition_file,
    file.path(run_output_dir, "zones", zone_set_grid$zone_set, "zone_composition.csv"),
    pattern = map(zone_set_grid),
    format = "file"
  ),
  tar_target(
    zone_composition_sets,
    readr::read_csv(zone_composition_file, show_col_types = FALSE) |>
      with_zone_set(zone_set_grid$zone_set, zone_set_grid$id_name),
    pattern = map(zone_set_grid, zone_composition_file)
  ),
  tar_target(zone_composition, from_zone_set(zone_composition_sets, primary_zone_set, zone_id_field)),
  # Wall-to-wall neighbourhood layers; value codes on the wiki page
  # "RUI definition/Raster codes".
  tar_target(
    neighbourhood_files,
    file.path(neighbourhood_dir, paste0(neighbourhood_stacks, ".vrt")),
    format = "file"
  ),
  # Class-group label shares per vegetation patch (composite, patch_id, one
  # column per label group); join to patch_ids_vegetation by composite
  # (band) and patch_id.
  tar_target(
    vegetation_patch_labels_file,
    file.path(neighbourhood_dir, "vegetation_patch_labels.csv"),
    format = "file"
  ),
  tar_target(
    vegetation_patch_labels,
    readr::read_csv(vegetation_patch_labels_file, show_col_types = FALSE)
  ),
  # Island table (2026-12-15): area and perimeter sides of each vegetation
  # patch (composite, min_settlement_ha, patch_id, area_ha,
  # settlement_sides, minor_built_sides, other_sides, barrier_sides,
  # road_vegetation_sides; the last two kinds added 2026-12-18). A side
  # facing a major road counts as what lies straight across it (up to
  # 100 m); road_vegetation_sides face another vegetation patch. The island
  # rule (Python reference: src/ukrui/islands.py; wiki RUI definition): a
  # patch is an island if it passes on its own, with enclosure =
  # settlement / (settlement + minor_built + other + road_vegetation),
  # floor = settlement / all sides and area <= max_island_ha; or if its
  # group of patches joined across roads (connected components of
  # vegetation_patch_road_pairs) passes, with the road sides between
  # members left out and areas summed. R port: island_patches() in
  # R/islands.R (checked by analysis/compare_island_rule.R).
  tar_target(
    vegetation_patch_sides_file,
    file.path(neighbourhood_dir, "vegetation_patch_sides.csv"),
    format = "file"
  ),
  tar_target(
    vegetation_patch_sides,
    readr::read_csv(vegetation_patch_sides_file, show_col_types = FALSE)
  ),
  # Road pairs (2026-12-18): for each patch, the vegetation patches its road
  # sides look across to (composite, min_settlement_ha, patch_id,
  # across_patch_id, sides); the edges of the island groups.
  tar_target(
    vegetation_patch_road_pairs_file,
    file.path(neighbourhood_dir, "vegetation_patch_road_pairs.csv"),
    format = "file"
  ),
  tar_target(
    vegetation_patch_road_pairs,
    readr::read_csv(vegetation_patch_road_pairs_file, show_col_types = FALSE)
  ),
  # Area of each vegetation patch within each zone (composite, zone id,
  # patch_id, area_ha; cells weighted by zone coverage). Join to
  # vegetation_patch_sides by composite and patch_id to sum island area per
  # zone for each candidate definition.
  tar_target(
    zone_patch_area_file,
    file.path(zone_dir, "zone_patch_area.csv"),
    format = "file"
  ),
  tar_target(
    zone_patch_area,
    readr::read_csv(zone_patch_area_file, show_col_types = FALSE)
  ),
  # Classic interface tables (2026-12-21), for each classic minimum
  # settlement size S. zone_edge: urban edge in metres per zone and facing
  # vegetation patch (composite, zone id, min_settlement_ha, patch_id,
  # edge_m); class it with edge_by_type() (R/classic.R).
  # zone_settlement_area: settlement area of patches >= S per zone (the
  # denominator). zone_classic_levels: settlement area per zone by the
  # largest vegetation patch size L within reach d (composite, zone id,
  # min_settlement_ha, reach_m, large_patch_ha, settlement_ha); sum it with
  # classic_settlement_area().
  tar_target(
    zone_edge_file,
    file.path(zone_dir, "zone_edge.csv"),
    format = "file"
  ),
  tar_target(
    zone_edge,
    readr::read_csv(zone_edge_file, show_col_types = FALSE)
  ),
  tar_target(
    zone_settlement_area_file,
    file.path(zone_dir, "zone_settlement_area.csv"),
    format = "file"
  ),
  tar_target(
    zone_settlement_area,
    readr::read_csv(zone_settlement_area_file, show_col_types = FALSE)
  ),
  tar_target(
    zone_classic_levels_file,
    file.path(zone_dir, "zone_classic_levels.csv"),
    format = "file"
  ),
  tar_target(
    zone_classic_levels,
    readr::read_csv(zone_classic_levels_file, show_col_types = FALSE)
  ),

  # Level table (option B, 2026-12-21; Python rule level_table): per zone set
  # and composite, the area of each combination of test levels per zone, and
  # per composite the island parameter sets behind its island_<k> columns
  # (beside the level codes, as they do not depend on zones). rui_type_area()
  # (R/rui_types.R) applies type order to it for any definition.
  #
  # One branch per zone set and composite (2026-12-22): each branch reads its
  # own table and keeps only the per-zone result, so memory holds one table
  # at a time (England 500 m veg_all: 7.3 million rows) and the tables never
  # enter the targets store.
  tar_target(composites, unlist(run_config$neighbourhood$vegetation_composites)),
  tar_target(
    level_grid,
    tidyr::expand_grid(zone_set_grid, composite = composites) |>
      dplyr::mutate(path = file.path(
        run_output_dir, "zones", .data$zone_set, "level_table", paste0(.data$composite, ".parquet")
      ))
  ),
  tar_target(level_table_file, level_grid$path, pattern = map(level_grid), format = "file"),
  tar_target(
    level_island_sets_files,
    file.path(neighbourhood_dir, "layers", "level_codes", paste0(composites, "__island_sets.csv")),
    format = "file"
  ),
  tar_target(
    level_island_sets,
    level_island_sets_files |>
      purrr::map(\(path) readr::read_csv(path, show_col_types = FALSE)) |>
      purrr::list_rbind()
  ),
  tar_target(level_sweep_values, level_sweep(run_config$neighbourhood)),
  # RUI type area per zone under the default definition, each zone set and
  # composite; rui_types_default is the primary set's, under its own id
  # column.
  tar_target(
    rui_types_sets,
    read_level_table(level_table_file) |>
      rui_type_area(
        level_island_sets, default_definition(run_config$neighbourhood, level_grid$composite),
        level_sweep_values, level_grid$id_name
      ) |>
      with_zone_set(level_grid$zone_set, level_grid$id_name),
    pattern = map(level_grid, level_table_file)
  ),
  tar_target(rui_types_default, from_zone_set(rui_types_sets, primary_zone_set, zone_id_field)),
  # Rule set (c) (2026-12-22): area per zone of each form and setting (size
  # class x remoteness) under the default definition, each zone set and
  # composite; rui_setting_default is the primary set's.
  tar_target(
    rui_setting_sets,
    read_level_table(level_table_file) |>
      rui_setting_area(
        level_island_sets, default_definition(run_config$neighbourhood, level_grid$composite),
        level_sweep_values, level_grid$id_name
      ) |>
      with_zone_set(level_grid$zone_set, level_grid$id_name),
    pattern = map(level_grid, level_table_file)
  ),
  tar_target(rui_setting_default, from_zone_set(rui_setting_sets, primary_zone_set, zone_id_field)),

  # ---- Definition sweep (v1, 2026-12-22; R/sweep.R) ------------------------
  # Every combination of the swept values of the config's sweep parameters
  # (252 definitions per composite in v1), applied to each zone set and
  # composite in one branch per level table. Per zone, kind and type the
  # branch keeps the mean, standard deviation, minimum and maximum area
  # across definitions and the share of definitions giving the type any
  # area (sweep_zones), and per definition the totals over all zones
  # (sweep_totals); the area of every definition in every zone is never
  # stored. Divide by valid_area_m2 / 10000 from zone_composition_sets for
  # shares of each zone's land.
  tar_target(sweep_parameters, unlist(run_config$sweep$parameters)),
  # The definitions by number, per composite, to look up the parameter
  # values behind sweep_totals$definition.
  tar_target(
    sweep_definition_table,
    composites |>
      purrr::map(\(composite) sweep_definitions(run_config$neighbourhood, composite, sweep_parameters)) |>
      purrr::list_rbind()
  ),
  tar_target(
    sweep_sets,
    {
      result <- sweep_zone_set(
        read_level_table(level_table_file), level_island_sets,
        dplyr::filter(sweep_definition_table, .data$composite == level_grid$composite),
        level_sweep_values, level_grid$id_name
      )
      list(
        zones = with_zone_set(result$zones, level_grid$zone_set, level_grid$id_name),
        totals = dplyr::mutate(result$totals, zone_set = level_grid$zone_set, .before = 1)
      )
    },
    pattern = map(level_grid, level_table_file),
    iteration = "list"
  ),
  tar_target(sweep_zones, purrr::map(sweep_sets, "zones") |> purrr::list_rbind()),
  tar_target(sweep_totals, purrr::map(sweep_sets, "totals") |> purrr::list_rbind())
)
