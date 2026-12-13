# Pipeline: LCM raster clipped to a study area -> land cover composition per
# zone and wall-to-wall neighbourhood layers.
#
# Run from the project root:
#   targets::tar_make()               # build (only out-of-date steps rerun)
#   targets::tar_read(zone_composition)
#   targets::tar_visnetwork()         # dependency graph
#
# To build a run other than the config's default_run:
#   Sys.setenv(RUI_RUN = "run_name"); targets::tar_make()
#
# Current stage: aspatial composition of each zone, plus the first
# wall-to-wall neighbourhood layers (masks, surface-spread and straight-line
# distances, settlements, vegetation patches with area, enclosure and class
# labels). Focal share, edge length and zone summaries of these layers come
# later.

library(targets)

tar_option_set(
  packages = c("terra", "sf", "exactextractr", "dplyr", "purrr")
)

tar_source("R")

# Which run to build. targets tracks this global, so changing it invalidates
# downstream targets. All runs share one _targets/ store for now; building
# several years/regions side by side (Phase 2) would use tar_map() from the
# tarchetypes package (not currently a dependency).
selected_run <- Sys.getenv("RUI_RUN", unset = "") |>
  (\(x) if (x == "") NULL else x)()

list(
  # ---- Configuration ---------------------------------------------------------
  tar_target(config_file, "config/config.yml", format = "file"),
  tar_target(run_config, read_run_config(config_file, run = selected_run)),
  # zone_id_field is the identifier's name in every output; the source file
  # may call it something else (zone_source_id_field), renamed on reading.
  tar_target(zone_source_id_field, run_config$zone_id_field),
  tar_target(zone_id_field, run_config$zone_id_name %||% zone_source_id_field),
  tar_target(class_codes, lcm_class_table(run_config$lcm_scheme)$class_code),
  tar_target(
    class_groups,
    run_config$class_groups |> validate_class_groups(class_codes)
  ),
  tar_target(
    composite_groups,
    run_config$composite_groups |> expand_composite_groups(class_groups)
  ),

  # ---- Inputs ----------------------------------------------------------------
  # format = "file" makes targets rerun downstream steps if the file changes.
  # For the shapefile only the .shp is tracked; edits to sidecar files alone
  # (.dbf, .prj) will not trigger a rebuild.
  tar_target(lcm_source_file, run_config$lcm_path, format = "file"),
  tar_target(study_area_source_file, run_config$study_area_path, format = "file"),
  tar_target(study_area_buffer_m, run_config$study_area_buffer_m),

  # Output folders as their own targets. A target that used run_config
  # directly would rerun whenever any setting in it changed; these strings
  # change only if derived_dir or run_name do, so downstream steps are not
  # invalidated by unrelated config edits.
  tar_target(run_derived_dir, file.path(run_config$derived_dir, run_config$run_name)),
  tar_target(neighbourhood_dir, file.path(run_derived_dir, "neighbourhood")),
  tar_target(zones_source_file, run_config$zones_path, format = "file"),

  # ---- Study area ------------------------------------------------------------
  # The union of the study-area polygons (core area, for selecting zones),
  # and the same buffered (for clipping the LCM). sf objects, so they can be
  # stored as targets.
  tar_target(
    study_area_polygon,
    sf::st_read(study_area_source_file, quiet = TRUE) |>
      study_area(name = run_config$run_name)
  ),
  tar_target(
    study_area_buffered,
    study_area_polygon |> buffer_study_area(study_area_buffer_m)
  ),

  # The source LCM clipped to the buffered study area, written as a tiled
  # copy (the source is strip-organised, slow for windowed reads). Cells
  # outside the buffer are NoData.
  tar_target(
    lcm_file,
    read_lcm(lcm_source_file) |>
      clip_raster(study_area_buffered) |>
      write_tiled_raster(file.path(run_derived_dir, "lcm_tiled.tif")),
    format = "file"
  ),
  # Zones in the core study area only (point on surface inside it).
  tar_target(
    zones,
    read_zones(zones_source_file, zone_source_id_field, id_name = zone_id_field) |>
      select_zones(study_area_polygon)
  ),

  # ---- Zonal composition -----------------------------------------------------
  # SpatRasters hold pointers to external memory and cannot be saved as targets,
  # so each step reads the raster from file.
  tar_target(
    class_fractions,
    read_lcm(lcm_file)[["class"]] |>
      zonal_class_fractions(zones, zone_id_field, class_codes)
  ),
  tar_target(
    zone_confidence,
    read_lcm(lcm_file) |>
      zonal_confidence_summary(zones, zone_id_field)
  ),
  tar_target(
    group_fractions,
    class_fractions |>
      summarise_class_groups(class_groups, zone_id_field, prefix = "grp_")
  ),
  tar_target(
    composite_fractions,
    class_fractions |>
      summarise_class_groups(composite_groups, zone_id_field, prefix = "cmp_")
  ),
  tar_target(
    zone_composition,
    list(class_fractions, group_fractions, composite_fractions, zone_confidence) |>
      purrr::reduce(dplyr::left_join, by = zone_id_field)
  ),

  # ---- Neighbourhood layers --------------------------------------------------
  # Wall-to-wall per-cell layers, one multi-layer GeoTIFF per target with
  # layers named after the class set. Split so that editing ember sets does
  # not rerun the (slow) surface distances, and vice versa.
  # neighbourhood_sets reruns on any config change (it reads run_config), but
  # it is cheap. Each mask then depends on its own slice, so editing ember
  # sets leaves the base and vegetation masks, and so the surface distances,
  # untouched: a target whose value is unchanged does not invalidate the
  # steps that use it.
  tar_target(
    neighbourhood_sets,
    run_config$neighbourhood |>
      neighbourhood_class_sets(class_groups, composite_groups)
  ),
  tar_target(base_sets, neighbourhood_sets[c("built", "barrier")]),
  tar_target(vegetation_sets, neighbourhood_sets$vegetation),
  tar_target(ember_sets, neighbourhood_sets$ember),
  tar_target(label_groups, neighbourhood_sets$labels),
  tar_target(patch_directions, run_config$neighbourhood$patch_directions),
  tar_target(min_settlement_ha, run_config$neighbourhood$min_settlement_ha),
  # Settlement sizes for which enclosure is computed: a subset of
  # min_settlement_ha (5 ha and above), to save run time. Enclosure is only
  # used for interface islands; see the comment in config.yml.
  tar_target(
    island_min_settlement_ha,
    run_config$neighbourhood$island_min_settlement_ha |>
      check_subset(min_settlement_ha, what = "island_min_settlement_ha")
  ),
  # Masks are 0/1 with NoData, so 255 (not 0) is the file's NoData value.
  tar_target(
    base_mask_file,
    read_lcm(lcm_file)[["class"]] |>
      class_masks(base_sets) |>
      write_tiled_raster(file.path(neighbourhood_dir, "masks_base.tif"), NAflag = 255),
    format = "file"
  ),
  tar_target(
    vegetation_mask_file,
    read_lcm(lcm_file)[["class"]] |>
      class_masks(vegetation_sets) |>
      write_tiled_raster(file.path(neighbourhood_dir, "masks_vegetation.tif"),
                         NAflag = 255),
    format = "file"
  ),
  tar_target(
    ember_mask_file,
    read_lcm(lcm_file)[["class"]] |>
      class_masks(ember_sets) |>
      write_tiled_raster(file.path(neighbourhood_dir, "masks_ember.tif"), NAflag = 255),
    format = "file"
  ),
  # Surface-spread distance (m) to each vegetation composite, around barriers
  # (water, rock and sediment).
  tar_target(
    vegetation_surface_distance_file,
    terra::rast(vegetation_mask_file) |>
      surface_distances(barrier_mask = terra::rast(base_mask_file)[["barrier"]]) |>
      write_tiled_raster(file.path(neighbourhood_dir, "surface_distance_vegetation.tif"),
                         datatype = "FLT4S", NAflag = NA),
    format = "file"
  ),
  # Straight-line distance (m) to each ember-producing set, ignoring water.
  tar_target(
    ember_straight_distance_file,
    terra::rast(ember_mask_file) |>
      straight_distances() |>
      write_tiled_raster(file.path(neighbourhood_dir, "straight_distance_ember.tif"),
                         datatype = "FLT4S", NAflag = NA),
    format = "file"
  ),

  # ---- Patches ---------------------------------------------------------------
  # Settlements: built cells in 8-connected built patches of at least each
  # candidate minimum size, one 0/1 layer per size ("settlement_<n>ha").
  tar_target(
    settlement_mask_file,
    terra::rast(base_mask_file)[["built"]] |>
      settlement_masks(min_settlement_ha, directions = patch_directions) |>
      write_tiled_raster(file.path(neighbourhood_dir, "settlement_masks.tif"),
                         NAflag = 255),
    format = "file"
  ),
  # Vegetation patch ids, one layer per composite. Ids start at 1, so 0 is
  # the file's NoData value; 32-bit because England may exceed 65535 patches.
  # Ids are arbitrary: the area, enclosure and label targets below all read
  # this one file so that they refer to the same patches.
  tar_target(
    vegetation_patch_id_file,
    terra::rast(vegetation_mask_file) |>
      patch_id_layers(directions = patch_directions) |>
      write_tiled_raster(file.path(neighbourhood_dir, "patch_ids_vegetation.tif"),
                         datatype = "INT4U", NAflag = 0),
    format = "file"
  ),
  # Patch area (ha) on each vegetation cell, one layer per composite.
  tar_target(
    vegetation_patch_area_file,
    terra::rast(vegetation_patch_id_file) |>
      patch_areas() |>
      write_tiled_raster(file.path(neighbourhood_dir, "patch_area_vegetation.tif"),
                         datatype = "FLT4S", NAflag = NA),
    format = "file"
  ),
  # Enclosure (0-1) of each vegetation patch by settlement, one layer per
  # composite x island minimum settlement size
  # ("<composite>__settlement_<n>ha").
  tar_target(
    vegetation_enclosure_file,
    terra::rast(vegetation_patch_id_file) |>
      vegetation_enclosures(
        settlements = terra::rast(settlement_mask_file)[[
          settlement_layer_name(island_min_settlement_ha)
        ]],
        barrier_mask = terra::rast(base_mask_file)[["barrier"]]
      ) |>
      write_tiled_raster(file.path(neighbourhood_dir, "enclosure_vegetation.tif"),
                         datatype = "FLT4S", NAflag = NA),
    format = "file"
  ),
  # Class-group label shares per vegetation patch (composite, patch_id, one
  # column per label group). Kept in the targets store; join to the id
  # raster by composite and patch_id.
  tar_target(
    vegetation_patch_labels,
    terra::rast(vegetation_patch_id_file) |>
      patch_class_share_table(read_lcm(lcm_file)[["class"]], label_groups)
  ),

  # ---- Outputs ---------------------------------------------------------------
  tar_target(
    zone_composition_csv,
    zone_composition |>
      write_zone_table(
        file.path(run_config$output_dir, run_config$run_name, "zone_composition.csv")
      ),
    format = "file"
  )
)
